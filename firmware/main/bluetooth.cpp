#include "bluetooth.hpp"

#include <esp_log.h>
#include <esp_random.h>
#include <esp_timer.h>
#include <host/ble_hs.h>
#include <host/util/util.h>
#include <nimble/nimble_port.h>
#include <nimble/nimble_port_freertos.h>
#include <services/gap/ble_svc_gap.h>
#include <services/gatt/ble_svc_gatt.h>
#include <string.h>

#include <atomic>

#include "app.hpp"
#include "network.hpp"

extern "C" void ble_store_config_init(void);

namespace bluetooth {
namespace {

const char* const TAG = "bluetooth";

// 56060f4x-29e1-4b59-b899-4340dd451354. Les telephones gardent cette table en memoire : ajouter a la fin, ne rien deplacer.
#define QLOCK_UUID(x) BLE_UUID128_INIT(0x54, 0x13, 0x45, 0xdd, 0x40, 0x43, 0x99, 0xb8, 0x59, 0x4b, 0xe1, 0x29, 0x40 + (x), 0x0f, 0x06, 0x56)
const ble_uuid128_t SERVICE = QLOCK_UUID(0), SETTINGS_ID = QLOCK_UUID(1), STATE_ID = QLOCK_UUID(2), COMMAND_ID = QLOCK_UUID(3), NETWORKS_ID = QLOCK_UUID(4);
enum Value : intptr_t { V_SETTINGS, V_STATE, V_COMMAND, V_NETWORKS };

struct Peer {                                              // un telephone relie ; seule la tache NimBLE y touche
    uint16_t handle = BLE_HS_CONN_HANDLE_NONE;
    bool trusted = false, listening = false, pairing = false;
    int64_t since = 0;
    size_t size = 0;
    char text[qlock::SETTINGS_TEXT];                       // valeur en cours de lecture : elle peut l'etre en plusieurs morceaux
} peers[CONFIG_BT_NIMBLE_MAX_CONNECTIONS];

constexpr uint32_t RENAME = 0x100, FORGET = 0x200;
constexpr int64_t SECOND = 1000000, PATIENCE = 45 * SECOND;            // au-dela, une liaison sans appairage est coupee
std::atomic<uint32_t> asked{0};                            // demandes du reste du programme, traitees par la tache NimBLE
std::atomic<int64_t> open_until{0};
std::atomic<int> phones_{0};
std::atomic<bool> ready{false};
ble_npl_event wake_;
ble_npl_callout timer_;
char name_[32] = "Horloge";
uint8_t address_ = 0;
uint16_t state_handle = 0;

int on_gap(ble_gap_event* e, void*);
void notify(const char* topic, uint16_t except = BLE_HS_CONN_HANDLE_NONE);

Peer* find(uint16_t handle) {
    for (Peer& p : peers) if (p.handle == handle) return &p;
    return nullptr;
}

bool welcome() { return phones_ == 0 || esp_timer_get_time() < open_until; }

void count() {
    ble_addr_t known[CONFIG_BT_NIMBLE_MAX_BONDS];
    int n = 0;
    ble_store_util_bonded_peers(known, &n, CONFIG_BT_NIMBLE_MAX_BONDS);
    phones_ = n;
}

int access(uint16_t handle, uint16_t, ble_gatt_access_ctxt* c, void* arg) {
    static char text[qlock::SETTINGS_TEXT];
    const Value value = (Value)(intptr_t)arg;
    Peer* p = find(handle);
    if (!p || !p->trusted) return BLE_ATT_ERR_INSUFFICIENT_AUTHEN;             // la pile l'a deja verifie
    if (c->op == BLE_GATT_ACCESS_OP_READ_CHR) {
        if (c->offset == 0) p->size = value == V_SETTINGS ? app::settings_text(p->text) : value == V_STATE ? app::state_text(p->text) : network::networks(p->text);
        return os_mbuf_append(c->om, p->text, (uint16_t)p->size) ? BLE_ATT_ERR_INSUFFICIENT_RES : 0;
    }
    uint16_t size = 0;
    if (ble_hs_mbuf_to_flat(c->om, text, sizeof text, &size)) return BLE_ATT_ERR_INVALID_ATTR_VALUE_LEN;
    const bool ok = value == V_SETTINGS ? app::change_settings(text, size) : app::command(text, size);
    memset(text, 0, sizeof text);                          // il a pu contenir le mot de passe du Wi-Fi
    if (ok && value == V_SETTINGS) notify("settings", handle);                 // pour les autres telephones
    return ok ? 0 : BLE_ATT_ERR_VALUE_NOT_ALLOWED;
}

constexpr ble_gatt_chr_flags READ = BLE_GATT_CHR_F_READ | BLE_GATT_CHR_F_READ_ENC | BLE_GATT_CHR_F_READ_AUTHEN;
constexpr ble_gatt_chr_flags WRITE = BLE_GATT_CHR_F_WRITE | BLE_GATT_CHR_F_WRITE_ENC | BLE_GATT_CHR_F_WRITE_AUTHEN;
constexpr ble_gatt_chr_flags NOTIFY = BLE_GATT_CHR_F_NOTIFY | BLE_GATT_CHR_F_NOTIFY_INDICATE_ENC | BLE_GATT_CHR_F_NOTIFY_INDICATE_AUTHEN;

ble_gatt_chr_def value(const ble_uuid128_t& id, Value v, ble_gatt_chr_flags flags, uint16_t* handle = nullptr) {
    ble_gatt_chr_def c = {};
    c.uuid = &id.u;
    c.access_cb = access;
    c.arg = (void*)v;
    c.flags = flags;
    c.val_handle = handle;
    return c;
}

const ble_gatt_chr_def VALUES[] = {value(SETTINGS_ID, V_SETTINGS, READ | WRITE), value(STATE_ID, V_STATE, READ | NOTIFY, &state_handle),
                                   value(COMMAND_ID, V_COMMAND, WRITE), value(NETWORKS_ID, V_NETWORKS, READ), {}};

ble_gatt_svc_def service() {
    ble_gatt_svc_def s = {};
    s.type = BLE_GATT_SVC_TYPE_PRIMARY;
    s.uuid = &SERVICE.u;
    s.characteristics = VALUES;
    return s;
}
const ble_gatt_svc_def SERVICES[] = {service(), {}};

void advertise() {
    if (ble_gap_adv_active() || !find(BLE_HS_CONN_HANDLE_NONE)) return;
    ble_hs_adv_fields f = {}, answer = {};
    f.flags = BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP;
    f.uuids128 = &SERVICE;
    f.num_uuids128 = 1;
    f.uuids128_is_complete = 1;
    answer.name = (const uint8_t*)name_;
    answer.name_len = (uint8_t)strlen(name_);
    answer.name_is_complete = 1;
    ble_gap_adv_params p = {};
    p.conn_mode = BLE_GAP_CONN_MODE_UND;
    p.disc_mode = BLE_GAP_DISC_MODE_GEN;
    p.itvl_min = BLE_GAP_ADV_ITVL_MS(150);
    p.itvl_max = BLE_GAP_ADV_ITVL_MS(250);
    const int rc = ble_gap_adv_set_fields(&f) || ble_gap_adv_rsp_set_fields(&answer) ? -1 : ble_gap_adv_start(address_, nullptr, BLE_HS_FOREVER, &p, on_gap, nullptr);
    if (rc) ESP_LOGE(TAG, "annonce impossible (%d)", rc);
}

int on_gap(ble_gap_event* e, void*) {
    switch (e->type) {
        case BLE_GAP_EVENT_CONNECT: {
            Peer* p = e->connect.status == 0 ? find(BLE_HS_CONN_HANDLE_NONE) : nullptr;
            if (p) { *p = Peer{}; p->handle = e->connect.conn_handle; p->since = esp_timer_get_time(); }
            else if (e->connect.status == 0) ble_gap_terminate(e->connect.conn_handle, BLE_ERR_REM_USER_CONN_TERM);
            advertise();
            return 0;
        }
        case BLE_GAP_EVENT_DISCONNECT:
            if (Peer* p = find(e->disconnect.conn.conn_handle)) {
                if (p->pairing) app::pairing_over(false);
                *p = Peer{};
            }
            advertise();
            return 0;
        case BLE_GAP_EVENT_PASSKEY_ACTION: {
            Peer* p = find(e->passkey.conn_handle);
            if (!p || e->passkey.params.action != BLE_SM_IOACT_DISP || !welcome()) {   // appairage ferme : aucun code
                ESP_LOGW(TAG, "appairage refuse");
                ble_gap_terminate(e->passkey.conn_handle, BLE_ERR_AUTH_FAIL);
                return 0;
            }
            ble_sm_io io = {};
            io.action = BLE_SM_IOACT_DISP;
            io.passkey = esp_random() % 1000000;           // un code neuf a chaque essai
            if (ble_sm_inject_io(p->handle, &io) == 0) { p->pairing = true; app::pairing_code(io.passkey); }
            return 0;
        }
        case BLE_GAP_EVENT_ENC_CHANGE: {
            Peer* p = find(e->enc_change.conn_handle);
            ble_gap_conn_desc d;
            if (!p || ble_gap_conn_find(p->handle, &d)) return 0;
            const bool paired = p->pairing;
            p->pairing = false;
            p->trusted = e->enc_change.status == 0 && d.sec_state.encrypted && d.sec_state.authenticated;
            if (paired) app::pairing_over(p->trusted);
            if (p->trusted) {
                if (paired) { open_until = 0; ESP_LOGI(TAG, "nouveau telephone"); }
                count();
            } else {
                if (d.sec_state.encrypted) ble_store_util_delete_peer(&d.peer_id_addr);        // appairage sans code : oublie
                ble_gap_terminate(p->handle, BLE_ERR_AUTH_FAIL);
            }
            return 0;
        }
        case BLE_GAP_EVENT_REPEAT_PAIRING: {               // le telephone a oublie l'horloge et recommence
            ble_gap_conn_desc d;
            if (!welcome() || ble_gap_conn_find(e->repeat_pairing.conn_handle, &d)) return BLE_GAP_REPEAT_PAIRING_IGNORE;
            ble_store_util_delete_peer(&d.peer_id_addr);
            return BLE_GAP_REPEAT_PAIRING_RETRY;
        }
        case BLE_GAP_EVENT_SUBSCRIBE:
            if (Peer* p = find(e->subscribe.conn_handle); p && e->subscribe.attr_handle == state_handle) p->listening = e->subscribe.cur_notify;
            return 0;
    }
    return 0;
}

// Au neuvieme telephone, le plus ancien est oublie. Mais la pile, qui n'a aucune place pour les CSFC, ferait de meme a
// chaque nouveau telephone : cette information-la se perd sans dommage.
int on_store(ble_store_status_event* e, void* arg) {
    if (e->event_code == BLE_STORE_EVENT_OVERFLOW && e->overflow.obj_type == BLE_STORE_OBJ_TYPE_CSFC) return BLE_HS_ESTORE_CAP;
    return ble_store_util_status_rr(e, arg);
}

void notify(const char* topic, uint16_t except) {          // le nom de ce qu'il faut relire
    for (const Peer& p : peers) {
        if (!p.trusted || !p.listening || p.handle == except) continue;
        os_mbuf* om = ble_hs_mbuf_from_flat(topic, (uint16_t)strlen(topic));
        if (om) ble_gatts_notify_custom(p.handle, state_handle, om);
    }
}

void on_wake(ble_npl_event*) {
    const uint32_t what = asked.exchange(0);
    if (what & FORGET) {
        ble_addr_t known[CONFIG_BT_NIMBLE_MAX_BONDS];
        int n = 0;
        ble_store_util_bonded_peers(known, &n, CONFIG_BT_NIMBLE_MAX_BONDS);
        for (int i = 0; i < n; i++) ble_gap_unpair(&known[i]);                 // coupe aussi la liaison
        for (Peer& p : peers) p.trusted = false;           // plus rien pour elles : leur numero peut deja servir a une autre
        count();
    }
    if (what & RENAME) {
        strlcpy(name_, app::settings().name, sizeof name_);
        ble_svc_gap_device_name_set(name_);
        ble_gap_adv_stop();
        advertise();
    }
    if (what & SETTINGS) notify("settings");
    if (what & STATE) notify("state");
    if (what & NETWORKS) notify("networks");
}

void on_timer(ble_npl_event*) {
    const int64_t now = esp_timer_get_time();
    for (const Peer& p : peers)
        if (p.handle != BLE_HS_CONN_HANDLE_NONE && !p.trusted && !p.pairing && now - p.since > PATIENCE) ble_gap_terminate(p.handle, BLE_ERR_REM_USER_CONN_TERM);
    advertise();                                           // au cas ou l'annonce se serait arretee
    ble_npl_callout_reset(&timer_, ble_npl_time_ms_to_ticks32(5000));
}

void on_sync() {
    if (ble_hs_util_ensure_addr(0) || ble_hs_id_infer_auto(0, &address_)) { ESP_LOGE(TAG, "pas d'adresse"); return; }
    count();
    advertise();
    ready = true;
    on_timer(nullptr);
    ESP_LOGI(TAG, "« %s », %d telephone(s) appaire(s)", name_, (int)phones_);
}

void ask(uint32_t what) {
    asked |= what;
    if (ready) ble_npl_eventq_put(nimble_port_get_dflt_eventq(), &wake_);
}

}  // namespace

void begin(const char* name) {
    strlcpy(name_, name, sizeof name_);
    if (nimble_port_init() != ESP_OK) { ESP_LOGE(TAG, "indisponible"); return; }       // l'horloge marche sans
    ble_npl_event_init(&wake_, on_wake, nullptr);
    ble_npl_callout_init(&timer_, nimble_port_get_dflt_eventq(), on_timer, nullptr);
    ble_hs_cfg.sync_cb = on_sync;
    ble_hs_cfg.store_status_cb = on_store;
    ble_hs_cfg.sm_io_cap = BLE_HS_IO_DISPLAY_ONLY;
    ble_hs_cfg.sm_bonding = 1;
    ble_hs_cfg.sm_mitm = 1;
    ble_hs_cfg.sm_sc = 1;
    ble_hs_cfg.sm_our_key_dist = ble_hs_cfg.sm_their_key_dist = BLE_SM_PAIR_KEY_DIST_ENC | BLE_SM_PAIR_KEY_DIST_ID;
    ble_svc_gap_init();
    ble_svc_gatt_init();
    ESP_ERROR_CHECK(ble_gatts_count_cfg(SERVICES));
    ESP_ERROR_CHECK(ble_gatts_add_svcs(SERVICES));
    ble_svc_gap_device_name_set(name_);
    ble_svc_gap_device_appearance_set(0x0100);             // horloge
    ble_store_config_init();
    nimble_port_freertos_init([](void*) { nimble_port_run(); nimble_port_freertos_deinit(); });
}

void rename() { ask(RENAME); }
void open(int seconds) { open_until = seconds ? esp_timer_get_time() + seconds * SECOND : 0; }
void forget_phones() { ask(FORGET); }
void changed(uint32_t topics) { ask(topics); }
int phones() { return phones_; }

}  // namespace bluetooth

# Fabriquer et monter l'horloge

Pour la révision 2.16. Les cotes sont dans les [plans](plans_cotes.pdf) ; pour la découpe, les DXF font foi.

## Faire fabriquer

**Carte** ([fichiers](../pcb/main/fab)). Sur jlcpcb.com, déposer le zip Gerber : 2 couches, 418 × 418 mm, 1,6 mm
d'épaisseur. Choisir l'assemblage standard des deux faces, puis donner `bom_jlc.csv` et `cpl_jlc.csv` (296 composants).
Contrôler dans l'aperçu l'orientation de chaque pièce (broche 1), les 4 LED d'angle et la découpe sous l'antenne.

**Bois** ([fichiers](../mech/exports/laser)). Découpe laser dans 4 plaques de 500 × 500 mm, 2 en MDF 5 mm et 2 en MDF
3 mm, un fichier par plaque. Couper de l'intérieur vers l'extérieur. Un seul trait sépare le bloc lumière du cadre :
c'est lui qui fait leur jeu. Les plaques 3 et 4 sont dessinées vues de l'arrière ; le calque `GRAVURE` porte les repères
du dos.

**Façade** ([fichiers](../mech/exports/laser)). Un fichier par langue : `facade_fr.dxf`, `facade_de.dxf` ou
`facade_en.dxf`. PMMA noir de 3 mm, 450 × 450 mm, lettres découpées au laser. En métal, choisir de l'aluminium de 2 mm au
plus : une plaque plus lourde risque de glisser sur ses aimants. Le métal réduit aussi la portée du Wi-Fi. Plus la plaque
est mince, mieux l'heure se lit de côté. Les ponts des lettres sont fragiles : la porter par les bords.

**Impression 3D** ([fichiers](../mech/exports/stl)). Le support mural et quatre cabochons noirs, collerette contre le
plateau. Rien n'a besoin d'être soutenu pendant l'impression.

Avant de couper, mesurer au pied à coulisse :

- le MDF de 5 : au moins 1,85 mm de plus que celui de 3, sinon le film dépasse du cadre et la façade s'en écarte ;
- les vis, tête comprise : au plus deux fois le 5, plus deux fois le 3, plus 1 mm, soit 17 mm avec des plaques à la
  cote. Une vis vendue pour 16 peut en faire 17,5 : sa pointe sortirait derrière l'horloge.

## Quincaillerie

| Nombre | Pièce |
|---:|---|
| 16 | vis à bois 3 × 16 mm à tête fraisée, filetées sur toute la longueur |
| 1 | vis M5 × 12 à tête bombée (ISO 7045) et un écrou bas de 2,7 mm (ISO 4035) |
| 8 | aimants Ø19,7 × 4,5 mm en néodyme |
| 8 | pastilles d'acier Ø30 × 0,3 mm |
| 1 | film diffusant de 0,25 mm, au contour de `film_diffusant_gabarit.dxf` |
| 1 | pile CR1220 |
| 1 | câble USB-C à fiche coudée, le fil partant perpendiculairement au grand côté de la prise |
| 4 | vis de 3 mm et chevilles, pour le support mural |
|  | colle à bois, époxy, frein-filet, apprêt et laque blanche |

## Programmer et essayer la carte

À faire dès la réception, avant de coller quoi que ce soit.

1. Mettre la pile, puis relier la carte à un ordinateur par sa prise USB-C.
2. Ouvrir un terminal là où est le programme ([fichiers](../firmware/exports)) et, avec [uv](https://docs.astral.sh/uv/),
   lancer `uvx esptool --chip esp32s3 write-flash "@flash_args"`. Si aucun port n'apparaît, tenir BOOT, appuyer sur RESET,
   puis relâcher BOOT. Une mise à jour se fait de la même façon et garde les réglages.
3. Les quatre LED d'angle clignotent. Relier l'application, comme au
   [premier démarrage](utilisation.md#premier-démarrage) : dans l'onglet « Horloge », « Essayer les LED » les passe toutes au
   rouge, au vert, au bleu puis au blanc, et la chaîne de LED comme l'horloge interne doivent être en état.

## Monter

1. **Pièce d'essai.** La couper dans une chute de 3 mm. Régler la compensation du trait jusqu'à ce que l'écrou M5 entre
   en force dans le logement marqué 7,9. Visser une vis dans chaque avant-trou, pointe dépassant de 1,6 mm : c'est
   l'avant-trou de 1 mm qui doit tenir le mieux. Sinon, corriger `screw_pilot_d` dans `design.toml` et refaire les
   fichiers avant de couper la plaque 3.
2. **Cadre et bloc lumière.** Coller la plaque 1 sur la plaque 2, panneaux encore emboîtés dans leurs couronnes, avec
   peu de colle près du trait. Emboîter à plat les deux équerres L3, queues d'aronde encollées, puis coller l'anneau
   derrière la couronne, raccords en haut et en bas. Si le bloc force ensuite dans le cadre, poncer son pourtour.
3. **Fraisures.** Fraiser à la main, à 90°, les 16 trous du panneau L1 (Ø6,4) : la tête doit arriver juste sous la
   surface. Une tête qui dépasse soulèverait le film.
4. **Écrou d'accroche.** Il entre dans la cale L4 par l'avant. Le tirer au ras de la face arrière avec la vis M5 et une
   rondelle, puis mettre une goutte d'époxy côté avant, sans toucher au filet.
5. **Corps.** Coller L4 sur le fond, sans colle autour de l'écrou : la vis M5, passée par le fond, la centre, et le
   cadre posé à sec l'oriente. Coller ensuite le cadre, bords alignés, et poncer les chants. Creuser le fond de 0,6 mm
   dans l'évidement de la pile, dont le support est plus haut que la cale.
6. **Laque.** Blanche, satinée ou brillante, sur le dos, les chants, le devant du cadre et celui du bloc, parois des
   puits comprises ; le reste du bois reste brut. Poncer et passer d'abord un apprêt, surtout sur les chants, qui
   boivent la peinture. Masquer le pourtour du bloc et l'intérieur du cadre, sinon le bloc n'entre plus, ainsi que les
   trous des aimants, où l'époxy doit prendre sur le bois. Passer autant de couches devant le bloc que devant le cadre.
   Repasser en noir les repères gravés au dos.
7. **Aimants.** Époxy au fond du trou, aimant, puis une réglette d'acier en travers avec du papier cuisson entre les
   deux : l'aimant se plaque dessous, au ras du bloc, le temps que la colle prenne. Leur sens est indifférent.
8. **Dos.** Mettre la vis M5 avec du frein-filet, tête à 6,8 mm du fond, et les cabochons dans leurs trous.
9. **Carte.** Poser la carte, puis le bloc, et mettre les 16 vis à la main en s'arrêtant dès que la tête est noyée : le
   filet n'a que 3 mm de MDF pour mordre. Au remontage, tourner d'abord la vis à l'envers jusqu'au déclic, pour
   reprendre le même filet. **Ne jamais visser le bloc sans la carte** : les pointes sortiraient derrière l'horloge.
10. **Film.** Essayer l'horloge, puis coller le film sur le bloc, par-dessus les vis et les aimants. Il faudra le
    décoller pour revenir à la carte.
11. **Façade.** Horloge à plat, poser une pastille sur le film en face de chaque aimant : elle y reste toute seule. Un
    film d'époxy sur chacune, puis la façade, alignée sur le cadre. Pas de colle cyanoacrylate, qui fissure le PMMA.
    Vérifier ensuite, horloge debout, qu'elle ne descend pas : seul le frottement la retient.

## Accrocher

Visser le support au mur, passage du câble vers le bas. Présenter l'horloge 9 mm trop haut et la descendre : la tête de la
vis M5 se prend dans le trou de serrure. Pour la décrocher, la soulever d'abord. Ne pas tirer fort sur le bas : le bras de
levier multiplie l'effort par 16 sur la vis.

Au dos, de haut en bas : capteur de lumière, vis d'accroche, prise USB-C, trous d'épingle BOOT (B) et RESET (R), boutons
☼, 1, 5 et 60.

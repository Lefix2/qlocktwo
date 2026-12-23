// Ce que la scene utilise de three.js. Pour refaire site/src/vendor/three.min.js :
//   esbuild site/outils/three-entry.js --bundle --minify --format=esm --target=es2020 --legal-comments=eof \
//     --alias:three=<paquet npm three>/build/three.module.js --outfile=site/src/vendor/three.min.js
export {
  AdditiveBlending, BufferAttribute, BufferGeometry, CanvasTexture, Color, CustomToneMapping, EquirectangularReflectionMapping,
  Group, LinearFilter, LinearMipmapLinearFilter, Mesh, MeshBasicMaterial, MeshStandardMaterial, PerspectiveCamera, PlaneGeometry,
  PMREMGenerator, Scene, ShaderChunk, ShaderMaterial, SRGBColorSpace, Vector3, Vector4, WebGLRenderer,
} from 'three';
export { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
export { HDRLoader } from 'three/addons/loaders/HDRLoader.js';

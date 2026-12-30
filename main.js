import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const DEFAULT_MODEL_URL = 'model/ComfyUI_00003.glb';
const viewer = document.getElementById('viewer');
const loadingEl = document.getElementById('loading');
const errorEl = document.getElementById('error');
const progressEl = document.getElementById('progress');
const infoEl = document.getElementById('model-info');
const autoRotateEl = document.getElementById('autorotate');
const resetButton = document.getElementById('reset-view');
const modelSelect = document.getElementById('model-select');
let currentModel = null;
let loadToken = 0;

const scene = new THREE.Scene();
scene.background = new THREE.Color(0xffffff);

const camera = new THREE.PerspectiveCamera(45, viewer.clientWidth / viewer.clientHeight, 0.1, 1000);
camera.position.set(4, 3, 6);

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setSize(viewer.clientWidth, viewer.clientHeight);
renderer.setPixelRatio(window.devicePixelRatio);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.outputColorSpace = THREE.SRGBColorSpace;
viewer.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.target.set(0, 0, 0);

// 環境光（PBRマテリアルの反射を自然にする）＋方向光
scene.environment = new THREE.PMREMGenerator(renderer)
  .fromScene(new RoomEnvironment(), 0.04).texture;
const light = new THREE.DirectionalLight(0xffffff, 3.0);
light.position.set(5, 8, 4);
scene.add(light);
scene.add(new THREE.AmbientLight(0xffffff, 0.8));
scene.add(new THREE.HemisphereLight(0xffffff, 0xddeeff, 0.8));

const grid = new THREE.GridHelper(10, 10, 0x888888, 0xcccccc);
grid.position.y = -0.001;
scene.add(grid);

let initialCameraPosition = camera.position.clone();
let initialTarget = controls.target.clone();

function disableNormalMap(object) {
  // normalMap のノイズがvoxelっぽい陰影の主因のため無効化する
  object.traverse((child) => {
    if (child.isMesh && child.material) {
      child.material.normalMap = null;
      child.material.normalScale = new THREE.Vector2(0, 0);
      child.material.needsUpdate = true;
    }
  });
}

function normalizeToFeet(object) {
  // モデルの下端を y=0、水平方向の中心を x=0, z=0 に揃える
  const box = new THREE.Box3().setFromObject(object);
  const center = box.getCenter(new THREE.Vector3());
  object.position.x -= center.x;
  object.position.y -= box.min.y;
  object.position.z -= center.z;
}

function fitCameraToModel(object) {
  const box = new THREE.Box3().setFromObject(object);
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  const maxDim = Math.max(size.x, size.y, size.z);
  const distance = (maxDim / 2) / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * 1.3;

  const direction = new THREE.Vector3(1, 0.6, 1).normalize();
  initialCameraPosition = center.clone().add(direction.multiplyScalar(distance));
  initialTarget = center.clone();
  camera.position.copy(initialCameraPosition);
  controls.target.copy(initialTarget);
  controls.update();
  infoEl.textContent =
    `サイズ: ${size.x.toFixed(2)} × ${size.y.toFixed(2)} × ${size.z.toFixed(2)}`;
}

function showError(message) {
  loadingEl.hidden = true;
  errorEl.hidden = false;
  document.getElementById('error-message').textContent = message;
  infoEl.textContent = '読み込み失敗';
}

function loadModel(url) {
  const token = ++loadToken;
  if (currentModel) {
    scene.remove(currentModel);
    currentModel = null;
  }
  errorEl.hidden = true;
  loadingEl.hidden = false;
  progressEl.textContent = '0%';
  infoEl.textContent = `読み込み中: ${url}`;

  new GLTFLoader().load(
    url,
    (gltf) => {
      if (token !== loadToken) return; // 選択が変わった古い読み込みは無視
      currentModel = gltf.scene;
      scene.add(currentModel);
      disableNormalMap(currentModel);
      normalizeToFeet(currentModel);
      fitCameraToModel(currentModel);
      loadingEl.hidden = true;
      infoEl.textContent = '読み込み完了';
    },
    (xhr) => {
      if (xhr.total > 0) {
        progressEl.textContent = `${Math.round((xhr.loaded / xhr.total) * 100)}%`;
      }
    },
    (error) => {
      if (token !== loadToken) return;
      console.error('GLTF load error:', error);
      showError(error?.message ?? String(error));
    }
  );
}

// model/ のディレクトリ一覧（python -m http.server 等）を解析して
// .glb / .gltf ファイルを自動で選択肢に追加する
async function discoverModels() {
  try {
    const res = await fetch('model/');
    if (!res.ok) throw new Error(`model/ の一覧取得失敗: ${res.status}`);
    const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
    const files = [...doc.querySelectorAll('a[href]')]
      .map((a) => decodeURIComponent(a.getAttribute('href')))
      .filter((href) => href && !href.startsWith('?') && !href.startsWith('../')
        && /\.(glb|gltf)$/i.test(href));
    if (!files.length) throw new Error('model/ にモデルファイルが見つかりません');
    modelSelect.innerHTML = '';
    for (const file of files.sort()) {
      const option = document.createElement('option');
      option.value = `model/${file}`;
      option.textContent = file;
      modelSelect.appendChild(option);
    }
    modelSelect.value = modelSelect.querySelector(`option[value="${DEFAULT_MODEL_URL}"]`)
      ? DEFAULT_MODEL_URL : modelSelect.options[0].value;
  } catch (e) {
    console.warn('モデル一覧の自動検出に失敗しました。既定モデルを使用します。', e);
    modelSelect.innerHTML = `<option value="${DEFAULT_MODEL_URL}">ComfyUI_00003.glb</option>`;
  }
  loadModel(modelSelect.value);
}

modelSelect.addEventListener('change', () => loadModel(modelSelect.value));
discoverModels();

autoRotateEl.addEventListener('change', () => {
  controls.autoRotate = autoRotateEl.checked;
  controls.autoRotateSpeed = 1.5;
});
resetButton.addEventListener('click', () => {
  camera.position.copy(initialCameraPosition);
  controls.target.copy(initialTarget);
  controls.update();
});

window.addEventListener('resize', () => {
  camera.aspect = viewer.clientWidth / viewer.clientHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(viewer.clientWidth, viewer.clientHeight);
});

renderer.setAnimationLoop(() => {
  controls.update();
  renderer.render(scene, camera);
});

// Rigged GLB characters for the 3D office.
//
// A character whose registry entry has `model.status: "ready"` is drawn from its GLB (converted
// from the reference PNG, see tools/office-characters). Every model carries the same clip names
// (registry `animations`), blended with short cross-fades. Until a model exists, or if it fails
// to load, the procedural figure from office-3d-models.ts stands in. Presentation only.
import * as THREE from "three";
import { GLTFLoader, type GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import { clone as cloneSkinned } from "three/examples/jsm/utils/SkeletonUtils.js";

import { characterModelUrl, type CharacterActivity, type OfficeCharacterEntry } from "@/lib/office-characters";

/** Standing height in office units (matches the procedural figures). */
const FIGURE_HEIGHT = 1.3;
const FADE_SECONDS = 0.35;

/** Which registry animation slot plays for each activity; missing clips fall back to idle. */
const SLOT_FOR_ACTIVITY: Record<CharacterActivity, "idle" | "walking" | "working" | "talking"> = {
  idle: "idle",
  reading: "idle",
  walking: "walking",
  sitting: "working",
  working: "working",
  typing: "working",
  talking: "talking",
  presenting: "talking",
  meeting: "talking",
};

const loader = new GLTFLoader();
const cache = new Map<string, Promise<GLTF>>();

/** Load (once) the character's GLB, or null when it has none yet. */
export function loadCharacterModel(character: OfficeCharacterEntry): Promise<GLTF> | null {
  const url = characterModelUrl(character);
  if (!url) return null;
  let pending = cache.get(url);
  if (!pending) {
    pending = loader.loadAsync(url);
    pending.catch(() => cache.delete(url));
    cache.set(url, pending);
  }
  return pending;
}

// ---- look: the model's colours are painted art, so the toon ramp stays light

let ramp: THREE.DataTexture | null = null;
function softRamp() {
  if (!ramp) {
    ramp = new THREE.DataTexture(new Uint8Array([205, 205, 205, 255, 238, 238, 238, 255, 255, 255, 255, 255]), 3, 1);
    ramp.minFilter = THREE.NearestFilter;
    ramp.magFilter = THREE.NearestFilter;
    ramp.generateMipmaps = false;
    ramp.needsUpdate = true;
  }
  return ramp;
}

let vertexMaterial: THREE.MeshToonMaterial | null = null;
const texturedMaterials = new Map<THREE.Texture, THREE.MeshToonMaterial>();
let inkMaterial: THREE.MeshBasicMaterial | null = null;

function bodyMaterial(original: THREE.Material | THREE.Material[]) {
  const map = Array.isArray(original) ? null : ((original as THREE.MeshStandardMaterial).map ?? null);
  if (map) {
    let material = texturedMaterials.get(map);
    if (!material) {
      map.colorSpace = THREE.SRGBColorSpace;
      material = new THREE.MeshToonMaterial({ map, gradientMap: softRamp() });
      texturedMaterials.set(map, material);
    }
    return material;
  }
  vertexMaterial ??= new THREE.MeshToonMaterial({ vertexColors: true, gradientMap: softRamp() });
  return vertexMaterial;
}

/** Inverted hull that follows the skin: pushed out before skinning, so it bends with the body. */
function outlineMaterial() {
  if (!inkMaterial) {
    inkMaterial = new THREE.MeshBasicMaterial({ color: 0x24262d, side: THREE.BackSide });
    inkMaterial.onBeforeCompile = (shader) => {
      shader.vertexShader = shader.vertexShader.replace(
        "#include <begin_vertex>",
        "#include <begin_vertex>\n  transformed += normalize(normal) * 0.0065;",
      );
    };
  }
  return inkMaterial;
}

export class SkinnedFigure {
  readonly object = new THREE.Group();
  /** Height of the hips while sitting, measured from the working clip. */
  readonly sitHipHeight: number;
  private readonly mixer: THREE.AnimationMixer;
  private readonly actions = new Map<string, THREE.AnimationAction>();
  private current: string | null = null;

  constructor(
    gltf: GLTF,
    private readonly character: OfficeCharacterEntry,
  ) {
    const model = cloneSkinned(gltf.scene);
    model.scale.setScalar(FIGURE_HEIGHT);
    const skinned: THREE.SkinnedMesh[] = [];
    model.traverse((node) => {
      if ((node as THREE.SkinnedMesh).isSkinnedMesh) skinned.push(node as THREE.SkinnedMesh);
    });
    for (const mesh of skinned) {
      mesh.material = bodyMaterial(mesh.material);
      mesh.castShadow = true;
      mesh.frustumCulled = false; // skinned bounds do not follow the animation
      const ink = new THREE.SkinnedMesh(mesh.geometry, outlineMaterial());
      ink.bind(mesh.skeleton, mesh.bindMatrix);
      ink.frustumCulled = false;
      mesh.parent?.add(ink);
    }
    this.object.add(model);

    this.mixer = new THREE.AnimationMixer(model);
    for (const [slot, config] of Object.entries(character.animations)) {
      const clip = THREE.AnimationClip.findByName(gltf.animations, config.clip);
      if (clip) this.actions.set(slot, this.mixer.clipAction(clip));
    }

    const hips = model.getObjectByName("DEF-hips");
    const sit = this.actions.get("working");
    let sitHip = 0.2;
    if (hips && sit) {
      sit.play();
      this.mixer.update(0);
      model.updateMatrixWorld(true);
      sitHip = hips.getWorldPosition(new THREE.Vector3()).y;
      sit.stop();
    }
    this.sitHipHeight = sitHip;
    this.setActivity("idle", 0);
  }

  get characterId() {
    return this.character.id;
  }

  /** Cross-fade to the clip for an activity; activities without a clip keep idle. */
  setActivity(activity: CharacterActivity, fade = FADE_SECONDS) {
    const slot = this.actions.has(SLOT_FOR_ACTIVITY[activity]) ? SLOT_FOR_ACTIVITY[activity] : "idle";
    if (slot === this.current) return;
    const next = this.actions.get(slot);
    if (!next) return;
    const previous = this.current ? this.actions.get(this.current) : undefined;
    next.reset().setEffectiveWeight(1).play();
    if (previous && fade > 0) previous.crossFadeTo(next, fade, true);
    else previous?.stop();
    this.current = slot;
  }

  setWalkRate(rate: number) {
    const walk = this.actions.get("walking");
    if (walk) walk.timeScale = rate;
  }

  update(dt: number) {
    this.mixer.update(dt);
  }

  dispose() {
    this.mixer.stopAllAction();
    this.object.removeFromParent();
  }
}

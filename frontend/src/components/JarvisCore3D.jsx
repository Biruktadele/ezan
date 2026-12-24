import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { createRobotAnimationController } from "../three/robotAnimationController";
import { sampleVisemeAtTime } from "../three/speechLipSync";

const SPEECH_MORPH_KEYS = [
  "Lower_Lip_Drop",
  "Mouth_Pucker_O",
  "Mouth_Wide_EE",
  "Lip_Press",
  "Upper_Lip_Raise",
];

const EMOTION_HEX = {
  normal: null,
  calm: 0x00e5ff,
  happy: 0x10b981,
  curious: 0xf59e0b,
  serious: 0x38bdf8,
  alert: 0xef4444,
};

const STATE_HEX = {
  READY: 0x00e5ff,
  IDLE: 0x00e5ff,
  LISTENING: 0x10b981,
  ANALYZING: 0xf59e0b,
  THINKING: 0xf59e0b,
  PROCESSING: 0x168bff,
  SPEAKING: 0x00e5ff,
  ERROR: 0xef4444,
  STOPPED: 0xef4444,
};

const EMISSIVE_MATERIALS = new Set([
  "accessories",
  "ear",
  "eye",
  "face1",
  "head_top_and_back_neck",
  "neck",
  "spin",
  "top_head",
]);

function makeGlowTexture(hexColor = "#00e5ff") {
  const canvas = document.createElement("canvas");
  canvas.width = 128;
  canvas.height = 128;
  const ctx = canvas.getContext("2d");
  const grad = ctx.createRadialGradient(64, 64, 2, 64, 64, 62);
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.28, hexColor);
  grad.addColorStop(0.65, "rgba(0, 180, 255, 0.22)");
  grad.addColorStop(1, "rgba(0, 0, 0, 0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(canvas);
}

function makeFloorShadowTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 256;
  const ctx = canvas.getContext("2d");
  const grad = ctx.createRadialGradient(128, 128, 8, 128, 128, 124);
  grad.addColorStop(0, "rgba(0, 229, 255, 0.16)");
  grad.addColorStop(0.35, "rgba(3, 8, 17, 0.55)");
  grad.addColorStop(0.7, "rgba(3, 8, 17, 0.2)");
  grad.addColorStop(1, "rgba(3, 8, 17, 0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 256, 256);
  return new THREE.CanvasTexture(canvas);
}

export default function JarvisCore3D({
  coreState = "READY",
  emotion = "normal",
  gestureRequest = null,
  analyserRef = null,
  speechSyncRef = null,
}) {
  const mountRef = useRef(null);
  const stateRef = useRef(coreState);
  const emotionRef = useRef(emotion);
  const animCtrlRef = useRef(null);
  const [loadPct, setLoadPct] = useState(0);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    stateRef.current = coreState;
    animCtrlRef.current?.setState(coreState);
  }, [coreState]);

  useEffect(() => {
    emotionRef.current = emotion || "normal";
  }, [emotion]);

  useEffect(() => {
    if (gestureRequest?.name) {
      animCtrlRef.current?.playGesture(gestureRequest.name, {
        explicit: Boolean(gestureRequest.explicit),
      });
    }
  }, [gestureRequest]);

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    const width = container.clientWidth || 560;
    const height = container.clientHeight || 520;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(32, width / height, 0.05, 100);
    const updateCameraFraming = (w, h) => {
      const aspect = w / Math.max(1, h);
      camera.aspect = aspect;
      const dist = aspect < 1.0 ? 5.75 : aspect < 1.25 ? 5.35 : 5.05;
      camera.position.set(0, 0.22, dist);
      camera.lookAt(0, 0.12, 0);
      camera.updateProjectionMatrix();
    };
    updateCameraFraming(width, height);

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.15;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    container.appendChild(renderer.domElement);

    // Balanced studio environment reflections matched to dark facility
    const pmrem = new THREE.PMREMGenerator(renderer);
    const envTex = pmrem.fromScene(new RoomEnvironment(), 0.05).texture;
    scene.environment = envTex;
    scene.environmentIntensity = 0.62;

    // Cinematic Lighting matched to the 4K command center skylights & cyan/blue rib strips
    const hemiFill = new THREE.HemisphereLight(0x8ecae6, 0x050d18, 0.58);
    scene.add(hemiFill);

    const keyLight = new THREE.DirectionalLight(0xe8f6ff, 1.95);
    keyLight.position.set(0.8, 3.2, 3.8);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(1024, 1024);
    keyLight.shadow.camera.near = 0.5;
    keyLight.shadow.camera.far = 12;
    keyLight.shadow.camera.left = -2.4;
    keyLight.shadow.camera.right = 2.4;
    keyLight.shadow.camera.top = 2.4;
    keyLight.shadow.camera.bottom = -2.4;
    keyLight.shadow.bias = -0.0008;
    scene.add(keyLight);

    const rimLeft = new THREE.PointLight(0x00e5ff, 5.5, 12);
    rimLeft.position.set(-2.6, 1.1, -0.6);
    scene.add(rimLeft);

    const rimRight = new THREE.PointLight(0x168bff, 5.5, 12);
    rimRight.position.set(2.6, 1.1, -0.6);
    scene.add(rimRight);

    const underFill = new THREE.PointLight(0x00afcb, 2.2, 10);
    underFill.position.set(0, -1.6, 2.0);
    scene.add(underFill);

    // Subtle holographic glow aura behind model for depth separation
    const glowTex = makeGlowTexture("#00e5ff");
    const glowSprite = new THREE.Sprite(
      new THREE.SpriteMaterial({
        map: glowTex,
        color: 0x00d8ff,
        transparent: true,
        opacity: 0.18,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      })
    );
    glowSprite.position.set(0, 0.2, -1.0);
    glowSprite.scale.set(3.4, 3.4, 1);
    scene.add(glowSprite);

    // Stationary grounded ambient contact shadow/light beneath robot
    const floorTex = makeFloorShadowTexture();
    const floorGeo = new THREE.PlaneGeometry(3.2, 3.2);
    const floorMat = new THREE.MeshBasicMaterial({
      map: floorTex,
      transparent: true,
      depthWrite: false,
    });
    const floorAnchor = new THREE.Mesh(floorGeo, floorMat);
    floorAnchor.rotation.x = -Math.PI * 0.46;
    floorAnchor.position.set(0, -1.08, -0.1);
    scene.add(floorAnchor);

    // Pivot group for real 3D robot face
    const modelPivot = new THREE.Group();
    scene.add(modelPivot);

    const emissiveMats = [];
    const morphMeshes = [];
    let headBone = null;
    let neckBone = null;
    let jawBone = null;
    let baseHeadRot = null;
    let baseNeckRot = null;
    let baseJawRot = null;

    let disposed = false;
    const loader = new GLTFLoader();
    loader.load(
      "./models/robot/robot.glb",
      (gltf) => {
        if (disposed) return;
        const root = gltf.scene;

        root.traverse((obj) => {
          if (obj.name === "CC_Base_Head_033" && !headBone) {
            headBone = obj;
            baseHeadRot = obj.rotation.clone();
          } else if (obj.name === "CC_Base_NeckTwist02_032" && !neckBone) {
            neckBone = obj;
            baseNeckRot = obj.rotation.clone();
          } else if ((obj.name === "Jaw_Pivot" || obj.name === "Jaw_Driver") && !jawBone) {
            jawBone = obj;
            baseJawRot = obj.rotation.clone();
          }

          if (obj.isMesh) {
            obj.castShadow = true;
            obj.receiveShadow = true;
            if (obj.morphTargetDictionary && obj.morphTargetInfluences) {
              morphMeshes.push(obj);
            }
            const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
            for (const mat of mats) {
              if (!mat) continue;
              const matName = (mat.name || "").toLowerCase();
              const isEye = matName.includes("eye");
              const hasEmissive =
                isEye ||
                Boolean(mat.emissiveMap) ||
                EMISSIVE_MATERIALS.has(matName);
              if (hasEmissive && mat.emissive) {
                if (isEye) {
                  mat.emissive.setHex(0x00f0ff);
                  mat.emissiveIntensity = Math.max(mat.emissiveIntensity || 0, 2.8);
                }
                emissiveMats.push({
                  mat,
                  baseIntensity: mat.emissiveIntensity || 1.5,
                  isEye,
                });
              }
            }
          }
        });

        // Auto-normalize scale & center into HUD viewport
        const normGroup = new THREE.Group();
        normGroup.add(root);
        normGroup.updateMatrixWorld(true);

        const box = new THREE.Box3().setFromObject(normGroup);
        const size = new THREE.Vector3();
        const center = new THREE.Vector3();
        box.getSize(size);
        box.getCenter(center);

        const maxDim = Math.max(size.x, size.y, size.z) || 1;
        const factor = 2.65 / maxDim;
        normGroup.scale.setScalar(factor);
        normGroup.updateMatrixWorld(true);

        const box2 = new THREE.Box3().setFromObject(normGroup);
        const center2 = new THREE.Vector3();
        box2.getCenter(center2);
        normGroup.position.set(-center2.x, -center2.y + 0.12, -center2.z);

        modelPivot.add(normGroup);
        modelPivot.updateMatrixWorld(true);

        // Initialize single AnimationMixer controller for existing Blender clips
        animCtrlRef.current = createRobotAnimationController(root, gltf.animations || []);
        animCtrlRef.current.setState(stateRef.current);

        setLoaded(true);
      },
      (xhr) => {
        if (xhr.total > 0) {
          setLoadPct(Math.round((xhr.loaded / xhr.total) * 100));
        }
      },
      (err) => {
        console.error("Failed to load 3D robot model:", err);
      }
    );

    const handleResize = () => {
      if (!container) return;
      const w = container.clientWidth || 560;
      const h = container.clientHeight || 520;
      updateCameraFraming(w, h);
      renderer.setSize(w, h);
    };
    const ro = new ResizeObserver(handleResize);
    ro.observe(container);

    let animId = 0;
    const clock = new THREE.Clock();
    const freqData = new Uint8Array(64);
    const currentMorphs = {};
    let nextBlinkTime = 2.8;
    let blinkAmount = 0;
    let speechHeadPitch = 0;
    let speechHeadYaw = 0;
    let speechHeadRoll = 0;
    let jawOpenCurrent = 0;
    let smoothedEnergy = 0;

    const setMorphSmooth = (name, target, speed = 0.28) => {
      const prev = currentMorphs[name] ?? 0;
      const next = prev + (target - prev) * speed;
      currentMorphs[name] = next;
      for (const mesh of morphMeshes) {
        const idx = mesh.morphTargetDictionary?.[name];
        if (idx !== undefined) {
          mesh.morphTargetInfluences[idx] = next;
        }
      }
    };

    const animate = () => {
      animId = requestAnimationFrame(animate);
      const dt = Math.min(clock.getDelta(), 0.05);
      const t = clock.elapsedTime;
      const st = stateRef.current;
      const emo = emotionRef.current || "normal";
      const targetHex = (emo !== "normal" && EMOTION_HEX[emo]) || STATE_HEX[st] || 0x00e5ff;
      const targetColor = new THREE.Color(targetHex);

      animCtrlRef.current?.update(dt);

      rimLeft.color.lerp(targetColor, 0.08);
      underFill.color.lerp(targetColor, 0.08);
      glowSprite.material.color.lerp(targetColor, 0.08);

      const isActive =
        st === "SPEAKING" || st === "ANALYZING" || st === "PROCESSING" || st === "LISTENING";
      const boost = isActive ? 1.85 : 1.0;

      // Update reactive emissive glow on robot eyes & circuits
      const pulse = 0.85 + 0.25 * Math.sin(t * 4.2 * boost);
      for (const item of emissiveMats) {
        item.mat.emissive.lerp(targetColor, 0.08);
        item.mat.emissiveIntensity = item.baseIntensity * (isActive ? 1.35 * pulse : 1.0);
      }

      // Natural periodic eye blinking
      if (t >= nextBlinkTime) {
        blinkAmount = 1.0;
        nextBlinkTime = t + 3.2 + Math.random() * 2.6;
      }
      blinkAmount = Math.max(0, blinkAmount - dt * 9.5);
      setMorphSmooth("Eye_Blink", blinkAmount, 0.65);

      // Facial expression morphs driven by emotion (normal = 0)
      setMorphSmooth("Mouth_Smile", emo === "happy" ? 0.52 : emo === "calm" ? 0.16 : 0, 0.12);
      setMorphSmooth("Mouth_Frown", emo === "serious" || emo === "alert" ? 0.42 : 0, 0.12);
      setMorphSmooth("Eye_Wide", emo === "curious" ? 0.48 : emo === "alert" ? 0.35 : 0, 0.14);
      setMorphSmooth("Eye_Squint", emo === "happy" ? 0.25 : emo === "serious" ? 0.28 : 0, 0.14);

      // Audio energy + silence-gated, syllable-paced viseme lip-sync & calm head movement
      let audioEnergy = 0;
      if (st === "SPEAKING" && analyserRef?.current) {
        analyserRef.current.getByteFrequencyData(freqData);
        let sum = 0;
        const bins = Math.min(24, freqData.length);
        for (let i = 1; i < bins; i++) sum += freqData[i];
        audioEnergy = Math.min(1, (sum / Math.max(1, bins - 1)) / 85);
      }
      // Smooth envelope: gentle attack, natural release so mouth follows real spoken volume
      const envRate = audioEnergy > smoothedEnergy ? Math.min(1, dt * 11.0) : Math.min(1, dt * 8.0);
      smoothedEnergy += (audioEnergy - smoothedEnergy) * envRate;

      let sampledViseme = null;
      if (st === "SPEAKING" && speechSyncRef?.current?.active && speechSyncRef.current.ctx) {
        const elapsed = speechSyncRef.current.ctx.currentTime - speechSyncRef.current.startedAt;
        sampledViseme = sampleVisemeAtTime(speechSyncRef.current.timeline, elapsed);
      }

      if (st === "SPEAKING") {
        // Silence gate: close mouth cleanly during pauses between words/sentences
        const speakingNow = smoothedEnergy >= 0.08;
        const amp = speakingNow ? Math.min(1, smoothedEnergy * 1.15) : 0;
        const morphRate = speakingNow ? Math.min(0.24, dt * 9.5) : Math.min(0.28, dt * 11.0);

        for (const key of SPEECH_MORPH_KEYS) {
          const targetWeight = !speakingNow
            ? 0
            : sampledViseme
            ? (sampledViseme[key] || 0) * amp
            : key === "Lower_Lip_Drop"
            ? amp * 0.65
            : 0;
          setMorphSmooth(key, Math.min(1, targetWeight), morphRate);
        }
        const targetJaw = !speakingNow
          ? 0
          : sampledViseme
          ? (sampledViseme.jaw || 0) * amp
          : amp * 0.42;
        jawOpenCurrent += (targetJaw - jawOpenCurrent) * morphRate;

        // Calm conversational head nods & turns aligned to spoken energy
        const targetPitch = Math.sin(t * 2.6) * 0.04 * (0.2 + amp) + (emo === "curious" ? -0.04 : 0);
        const targetYaw = Math.sin(t * 1.2) * 0.06;
        const targetRoll = Math.sin(t * 1.6) * 0.028 + (emo === "curious" ? 0.06 : 0);
        speechHeadPitch += (targetPitch - speechHeadPitch) * 0.09;
        speechHeadYaw += (targetYaw - speechHeadYaw) * 0.08;
        speechHeadRoll += (targetRoll - speechHeadRoll) * 0.08;
      } else {
        smoothedEnergy = 0;
        for (const key of SPEECH_MORPH_KEYS) {
          setMorphSmooth(key, 0, 0.22);
        }
        jawOpenCurrent += (0 - jawOpenCurrent) * 0.22;
        const idlePitch = emo === "curious" ? -0.035 : 0;
        const idleRoll = emo === "curious" ? 0.05 : 0;
        speechHeadPitch += (idlePitch - speechHeadPitch) * 0.1;
        speechHeadYaw += (0 - speechHeadYaw) * 0.1;
        speechHeadRoll += (idleRoll - speechHeadRoll) * 0.1;
      }

      if (jawBone && baseJawRot) {
        jawBone.rotation.x = baseJawRot.x + jawOpenCurrent * 0.26;
      }
      if (headBone && baseHeadRot) {
        headBone.rotation.x = baseHeadRot.x + speechHeadPitch;
        headBone.rotation.y = baseHeadRot.y + speechHeadYaw;
        headBone.rotation.z = baseHeadRot.z + speechHeadRoll;
      }
      if (neckBone && baseNeckRot) {
        neckBone.rotation.x = baseNeckRot.x + speechHeadPitch * 0.45;
        neckBone.rotation.y = baseNeckRot.y + speechHeadYaw * 0.45;
      }

      // Idle breathing & subtle sway (normal resting posture)
      const targetYaw = Math.sin(t * 0.55) * 0.06;
      modelPivot.rotation.y += (targetYaw - modelPivot.rotation.y) * 0.07;
      modelPivot.rotation.x += (0 - modelPivot.rotation.x) * 0.07;
      modelPivot.position.y = Math.sin(t * 1.4) * 0.03;

      renderer.render(scene, camera);
    };
    animate();

    return () => {
      disposed = true;
      cancelAnimationFrame(animId);
      ro.disconnect();
      animCtrlRef.current?.dispose();
      animCtrlRef.current = null;
      glowTex.dispose();
      glowSprite.material.dispose();
      floorTex.dispose();
      floorGeo.dispose();
      floorMat.dispose();
      modelPivot.traverse((obj) => {
        if (obj.isMesh) {
          obj.geometry?.dispose();
          const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
          for (const m of mats) {
            if (!m) continue;
            Object.values(m).forEach((val) => {
              if (val && val.isTexture) val.dispose();
            });
            m.dispose();
          }
        }
      });
      pmrem.dispose();
      envTex.dispose();
      renderer.dispose();
      if (renderer.domElement && renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, []);

  return (
    <div className="relative w-full h-full">
      <div ref={mountRef} className="w-full h-full" />
      {!loaded && (
        <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
          <div className="w-14 h-14 rounded-full border-2 border-cyan-400/30 border-t-cyan-300 animate-spin mb-2" />
          <span className="font-mono-hud text-[11px] tracking-widest text-cyan-300">
            LOADING 3D NEURAL CHASSIS {loadPct > 0 ? `${loadPct}%` : "..."}
          </span>
        </div>
      )}
    </div>
  );
}

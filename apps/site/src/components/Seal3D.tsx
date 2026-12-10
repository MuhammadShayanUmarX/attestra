"use client";

/* The Attestra seal (Design Pack, Foundations 06).
 * Four plates, bottom → top: dependencies, code logic (blue lines), a defect (red band),
 * the verified seal (ember). Turns slowly in 3D; the plates open into separate pieces and close
 * again in a loop (and open further on scroll). Tilts ±8° toward the cursor. Reduced motion: still, half open.
 * Matte materials, one warm key light, soft ember glow. */
import { Canvas, useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

const SIZE = 2.6;
const THICK = 0.09;
const GAP = 0.5;

function roundedSquare(size: number, r: number) {
  const s = new THREE.Shape();
  const h = size / 2;
  s.moveTo(-h + r, -h);
  s.lineTo(h - r, -h);
  s.quadraticCurveTo(h, -h, h, -h + r);
  s.lineTo(h, h - r);
  s.quadraticCurveTo(h, h, h - r, h);
  s.lineTo(-h + r, h);
  s.quadraticCurveTo(-h, h, -h, h - r);
  s.lineTo(-h, -h + r);
  s.quadraticCurveTo(-h, -h, -h + r, -h);
  return s;
}

function usePlateGeometry() {
  return useMemo(() => {
    const g = new THREE.ExtrudeGeometry(roundedSquare(SIZE, 0.16), {
      depth: THICK, bevelEnabled: true, bevelThickness: 0.02, bevelSize: 0.02, bevelSegments: 3, curveSegments: 10,
    });
    g.rotateX(-Math.PI / 2); // lie flat, extrude upwards
    return g;
  }, []);
}

/** Square outline (diamond emblem on the seal). */
function useRingGeometry(outer: number, width: number) {
  return useMemo(() => {
    const s = roundedSquare(outer, 0.04);
    s.holes.push(new THREE.Path(roundedSquare(outer - width * 2, 0.02).getPoints()));
    const g = new THREE.ExtrudeGeometry(s, { depth: 0.035, bevelEnabled: false });
    g.rotateX(-Math.PI / 2);
    return g;
  }, [outer, width]);
}

const CYCLE = 7.5; // seconds: closed → open → hold → closed
const CLOSED_GAP = 0.13;
const OPEN_GAP = 0.85;
const SPIN = (Math.PI * 2) / 20; // one full turn every 20 s

const ease = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2); // easeInOutCubic

/** 0 = stacked, 1 = fully open, looping. */
function openAmount(t: number) {
  const c = t % CYCLE;
  if (c < 1.0) return 0; // closed
  if (c < 2.6) return ease((c - 1.0) / 1.6); // opening
  if (c < 5.6) return 1; // open
  if (c < 7.2) return 1 - ease((c - 5.6) / 1.6); // closing
  return 0;
}

function Plates({ reduced }: { reduced: boolean }) {
  const tilt = useRef<THREE.Group>(null);
  const spin = useRef<THREE.Group>(null);
  const layers = useRef<(THREE.Group | null)[]>([]);
  const plate = usePlateGeometry();
  const ring = useRingGeometry(1.1, 0.13);
  const target = useRef({ x: 0, y: 0, spread: 0 });

  useFrame((state, dt) => {
    const g = tilt.current;
    if (!g || !spin.current) return;
    const t = target.current;
    const time = state.clock.elapsedTime;
    if (!reduced) {
      t.x = state.pointer.y * THREE.MathUtils.degToRad(8);
      t.y = state.pointer.x * THREE.MathUtils.degToRad(8);
      const vh = typeof window !== "undefined" ? window.innerHeight : 800;
      t.spread = Math.min(1, (typeof window !== "undefined" ? window.scrollY : 0) / vh);
      spin.current.rotation.y += SPIN * dt; // 3D turntable rotation
    }
    const k = reduced ? 1 : 1 - Math.exp(-6 * dt); // critically-damped-ish follow; still pose when reduced
    g.rotation.x += (t.x - g.rotation.x) * k;
    g.rotation.z += (-t.y - g.rotation.z) * k;
    if (!reduced) g.position.y = Math.sin(time * 0.8) * 0.04;

    // open into pieces: loop, plus extra spread while scrolling
    const open = reduced ? 0.6 : Math.max(openAmount(time), t.spread);
    const gap = CLOSED_GAP + (OPEN_GAP - CLOSED_GAP) * open;
    layers.current.forEach((l, i) => {
      if (!l) return;
      const goal = i * gap + (i === 3 ? 0.12 * open : 0);
      l.position.y += (goal - l.position.y) * k;
      // each piece twists a little as it lifts off, alternating direction
      const twist = (i - 1.5) * 0.16 * open;
      l.rotation.y += (twist - l.rotation.y) * k;
    });
  });

  const dark = ["#22282b", "#2a3135", "#313a3f"];
  return (
    <group ref={tilt}>
    <group ref={spin} position={[0, 0, 0]}>
      {/* 1 · dependencies */}
      <group ref={(el) => { layers.current[0] = el; }}>
        <mesh geometry={plate} castShadow receiveShadow>
          <meshStandardMaterial color={dark[0]} roughness={0.85} metalness={0.1} />
        </mesh>
      </group>
      {/* 2 · code logic: blue lines */}
      <group ref={(el) => { layers.current[1] = el; }}>
        <mesh geometry={plate} castShadow receiveShadow>
          <meshStandardMaterial color={dark[1]} roughness={0.8} metalness={0.1} />
        </mesh>
        {Array.from({ length: 9 }, (_, i) => (
          <mesh key={i} position={[-0.25 + ((i * 37) % 5) * 0.08, THICK + 0.026, -1.05 + i * 0.26]}>
            <boxGeometry args={[1.5 - ((i * 53) % 7) * 0.12, 0.006, 0.05]} />
            <meshStandardMaterial color="#7fb2ff" emissive="#7fb2ff" emissiveIntensity={0.35} transparent opacity={0.7} />
          </mesh>
        ))}
      </group>
      {/* 3 · the defect */}
      <group ref={(el) => { layers.current[2] = el; }}>
        <mesh geometry={plate} castShadow receiveShadow>
          <meshStandardMaterial color={dark[2]} roughness={0.8} metalness={0.1} />
        </mesh>
        <mesh position={[-0.35, THICK + 0.026, 0]}>
          <boxGeometry args={[0.42, 0.006, SIZE - 0.2]} />
          <meshStandardMaterial color="#ff5d6c" emissive="#ff5d6c" emissiveIntensity={0.5} transparent opacity={0.8} />
        </mesh>
      </group>
      {/* 4 · verified seal */}
      <group ref={(el) => { layers.current[3] = el; }}>
        <mesh geometry={plate} castShadow>
          <meshStandardMaterial color="#ff5a1f" emissive="#ff4a10" emissiveIntensity={0.28} roughness={0.55} metalness={0.05} />
        </mesh>
        <mesh geometry={ring} position={[0, THICK + 0.02, 0]}>
          <meshStandardMaterial color="#0c0e0d" roughness={0.9} />
        </mesh>
        <mesh position={[0, THICK + 0.04, 0]}>
          <boxGeometry args={[0.36, 0.035, 0.36]} />
          <meshStandardMaterial color="#0c0e0d" roughness={0.9} />
        </mesh>
        <pointLight position={[0, -0.25, 0]} color="#ff5a1f" intensity={6} distance={3.5} decay={2} />
      </group>
    </group>
    </group>
  );
}

export default function Seal3D({ reduced = false }: { reduced?: boolean }) {
  return (
    <Canvas
      shadows={{ type: THREE.PCFShadowMap }}
      dpr={[1, 2]}
      frameloop={reduced ? "demand" : "always"}
      camera={{ position: [7, 8.6, 7], fov: 30 }}
      onCreated={({ camera }) => camera.lookAt(0, 1.2, 0)}
      gl={{ antialias: true, alpha: true, powerPreference: "low-power" }}
      aria-hidden
    >
      <ambientLight intensity={0.5} />
      <hemisphereLight args={["#fff1e6", "#0c0e0d", 0.6]} />
      <directionalLight position={[4, 7, 2]} intensity={2.1} color="#fff1e6" castShadow shadow-mapSize={[1024, 1024]} />
      <directionalLight position={[-5, 2, -3]} intensity={0.35} color="#7fb2ff" />
      <Plates reduced={reduced} />
    </Canvas>
  );
}

"use client";

/* The Attestra seal (Design Pack, Foundations 06).
 * Four plates, bottom → top: dependencies, code logic (blue lines), a defect (red band),
 * the verified seal (ember). Tilts ±8° toward the cursor; layers separate on scroll.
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

function Plates({ reduced }: { reduced: boolean }) {
  const group = useRef<THREE.Group>(null);
  const layers = useRef<(THREE.Group | null)[]>([]);
  const plate = usePlateGeometry();
  const ring = useRingGeometry(1.1, 0.13);
  const target = useRef({ x: 0, y: 0, spread: 0 });

  useFrame((state, dt) => {
    const g = group.current;
    if (!g) return;
    const t = target.current;
    if (!reduced) {
      t.x = state.pointer.y * THREE.MathUtils.degToRad(8);
      t.y = state.pointer.x * THREE.MathUtils.degToRad(8);
      const vh = typeof window !== "undefined" ? window.innerHeight : 800;
      t.spread = Math.min(1, (typeof window !== "undefined" ? window.scrollY : 0) / vh);
    }
    const k = 1 - Math.exp(-6 * dt); // critically-damped-ish follow
    g.rotation.x += (t.x - g.rotation.x) * k;
    g.rotation.z += (-t.y - g.rotation.z) * k;
    if (!reduced) g.position.y = Math.sin(state.clock.elapsedTime * 0.8) * 0.04;
    layers.current.forEach((l, i) => {
      if (!l) return;
      const goal = i * (GAP + t.spread * 0.38) + (i === 3 ? 0.12 : 0);
      l.position.y += (goal - l.position.y) * k;
    });
  });

  const dark = ["#22282b", "#2a3135", "#313a3f"];
  return (
    <group ref={group}>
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
  );
}

export default function Seal3D({ reduced = false }: { reduced?: boolean }) {
  return (
    <Canvas
      shadows={{ type: THREE.PCFShadowMap }}
      dpr={[1, 2]}
      frameloop={reduced ? "demand" : "always"}
      camera={{ position: [6, 8.2, 6], fov: 30 }}
      onCreated={({ camera }) => camera.lookAt(0, 0.75, 0)}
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

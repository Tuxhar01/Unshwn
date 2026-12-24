
import { useEffect, useRef, useState, type MutableRefObject } from 'react'
import * as THREE from 'three'

interface OrbitSculptureProps {
  paused: boolean
  scrollProgressRef: MutableRefObject<number>
  variant?: 'hero' | 'closing'
  className?: string
}

const VERTEX_SHADER = `
  uniform float uTime;
  uniform float uPixelRatio;
  uniform float uScroll;
  uniform float uMode; // 0.0 = hero persistent, 1.0 = closing crown
  attribute float aPhase;
  attribute float aSize;
  attribute float aCluster;
  attribute vec3 aClusterOffset;
  attribute vec3 aColor;
  varying vec3 vColor;
  varying float vDepth;
  varying float vPulse;

  void main() {
    float t = uTime * 0.55;

    // Chapter A (0.00-0.18): unified sculpted orbital knot
    // Chapter B (0.20-0.50): smooth expansion into 5 coherent clusters
    // Chapter C (0.50-0.78): clusters 0,1,2 pull inward; 3,4 drift outward/dim
    // Closing variant stays calm & unified
    float spread = (1.0 - uMode) * smoothstep(0.14, 0.42, uScroll) * (1.0 - smoothstep(0.72, 0.94, uScroll));
    float converge = (1.0 - uMode) * smoothstep(0.48, 0.68, uScroll) * (1.0 - smoothstep(0.84, 0.98, uScroll));
    float isUnrelated = step(2.5, aCluster);

    float breathing = sin(t * 1.15 + aPhase * 6.28318) * 0.042;
    vec3 knotPos = position * (1.0 + breathing);

    // Compact cluster shell around each post anchor
    vec3 localOffset = (position - aClusterOffset * 0.35) * 0.24;
    vec3 clusterPos = aClusterOffset + localOffset;

    vec3 pos = mix(knotPos, clusterPos, spread * 0.88);

    // Pull unrelated clusters outward & push related inward during connections chapter
    vec3 driftDir = normalize(aClusterOffset + vec3(0.001, 0.001, 0.0));
    pos += driftDir * isUnrelated * converge * 1.4;
    pos = mix(pos, pos * 0.86, (1.0 - isUnrelated) * converge * 0.35);

    // Gentle orbital wave
    pos.y += sin(t * 0.85 + aPhase * 12.566) * 0.025;
    pos.x += cos(t * 0.65 + aCluster * 1.9) * 0.018;

    vec4 mvPosition = modelViewMatrix * vec4(pos, 1.0);
    gl_Position = projectionMatrix * mvPosition;

    float dist = max(-mvPosition.z, 1.2);
    float pulse = pow(0.5 + 0.5 * sin(aPhase * 18.849 - uTime * 1.85), 6.0);
    vPulse = pulse;

    // Dim unrelated clusters slightly in connections chapter
    float dimFactor = mix(1.0, 0.32, isUnrelated * converge);
    vColor = aColor * dimFactor;
    vDepth = smoothstep(10.5, 2.8, dist);

    gl_PointSize = aSize * uPixelRatio * (18.0 / dist) * (1.0 + pulse * 0.42);
  }
`

const FRAGMENT_SHADER = `
  varying vec3 vColor;
  varying float vDepth;
  varying float vPulse;

  void main() {
    vec2 uv = gl_PointCoord - vec2(0.5);
    float d = length(uv);
    if (d > 0.5) discard;

    float core = smoothstep(0.5, 0.04, d);
    float glow = pow(core, 2.0);
    vec3 warm = mix(vColor, vec3(1.0, 0.95, 0.90), vPulse * 0.38);
    float alpha = glow * (0.20 + vDepth * 0.62 + vPulse * 0.18);

    gl_FragColor = vec4(warm, alpha);
  }
`

/**
 * Generates a dense, cohesive toroidal orbital sculpture with structured
 * filament rows along a (p=2, q=3) trefoil surface plus a delicate outer halo.
 */
function buildSculptureGeometry(
  particleCount: number,
  closing: boolean,
): THREE.BufferGeometry {
  const positions = new Float32Array(particleCount * 3)
  const phases = new Float32Array(particleCount)
  const sizes = new Float32Array(particleCount)
  const clusters = new Float32Array(particleCount)
  const clusterOffsets = new Float32Array(particleCount * 3)
  const colors = new Float32Array(particleCount * 3)

  const ivory = new THREE.Color('#FFF5ED')
  const highlight = new THREE.Color('#FFD3BC')
  const peach = new THREE.Color('#FFAD8E')
  const copper = new THREE.Color('#FF845E')
  const deepCopper = new THREE.Color('#B64D30')

  const centers = [
    new THREE.Vector3(-2.15, 0.55, 0.35),
    new THREE.Vector3(-1.05, -0.78, 0.5),
    new THREE.Vector3(0.05, 0.18, 0.05),
    new THREE.Vector3(1.25, 0.85, -0.3),
    new THREE.Vector3(2.25, -0.58, -0.45),
  ]

  const p = 2
  const q = 3
  const coreCount = Math.floor(particleCount * 0.86)
  const rings = 24
  const scale = closing ? 0.68 : 0.84

  for (let i = 0; i < particleCount; i++) {
    const i3 = i * 3
    let x: number
    let y: number
    let z: number
    let phase: number
    let colorMix: number

    if (i < coreCount) {
      const u = (i / coreCount) * Math.PI * 2
      const ring = i % rings
      const v = (ring / rings) * Math.PI * 2 + u * 5.0
      phase = (u / (Math.PI * 2) + ring * 0.023) % 1

      // Sculptural trefoil centerline with smooth ribbon cross-section
      const r = (1.68 + 0.62 * Math.cos(q * u)) * scale
      const cx = r * Math.cos(p * u)
      const cy = r * Math.sin(p * u)
      const cz = 0.72 * Math.sin(q * u) * scale

      // Tangent frame for orderly surface filament rows
      const eps = 0.01
      const r2 = (1.68 + 0.62 * Math.cos(q * (u + eps))) * scale
      const tx = r2 * Math.cos(p * (u + eps)) - cx
      const ty = r2 * Math.sin(p * (u + eps)) - cy
      const tz = 0.72 * Math.sin(q * (u + eps)) * scale - cz
      const tLen = Math.hypot(tx, ty, tz) || 1
      const nx = -ty / tLen
      const ny = tx / tLen
      const nz = 0
      const bx = (ty * nz - tz * ny) / tLen
      const by = (tz * nx - tx * nz) / tLen
      const bz = (tx * ny - ty * nx) / tLen

      const ribbonA = 0.56 * scale * (0.82 + 0.18 * Math.sin(q * u))
      const ribbonB = 0.28 * scale
      const cv = Math.cos(v)
      const sv = Math.sin(v)

      x = cx + nx * cv * ribbonA + bx * sv * ribbonB
      y = cy + ny * cv * ribbonA + by * sv * ribbonB
      z = cz + nz * cv * ribbonA + bz * sv * ribbonB

      colorMix = 0.5 + 0.5 * Math.sin(v * 0.5 + u * 1.5)
      sizes[i] = 0.92 + (ring % 4 === 0 ? 0.52 : 0.18)
    } else {
      // Subtle outer orbital halo shell
      const idx = i - coreCount
      const total = Math.max(1, particleCount - coreCount)
      const u = (idx / total) * Math.PI * 2
      const phi = Math.acos(1 - 2 * (((idx * 0.6180339887) % 1)))
      const radius = (2.68 + 0.16 * Math.sin(u * 3.0)) * scale
      x = Math.sin(phi) * Math.cos(u) * radius
      y = Math.cos(phi) * radius * 0.64
      z = Math.sin(phi) * Math.sin(u) * radius * 0.85
      phase = idx / total
      colorMix = 0.75 + 0.25 * Math.sin(u * 2.0)
      sizes[i] = 0.72
    }

    positions[i3] = x
    positions[i3 + 1] = y
    positions[i3 + 2] = z
    phases[i] = phase

    const clusterIndex = Math.floor(phase * 5) % 5
    clusters[i] = clusterIndex
    const cOff = centers[clusterIndex]
    clusterOffsets[i3] = cOff.x
    clusterOffsets[i3 + 1] = cOff.y
    clusterOffsets[i3 + 2] = cOff.z

    const c =
      colorMix > 0.86
        ? ivory
        : colorMix > 0.66
          ? highlight
          : colorMix > 0.44
            ? peach
            : colorMix > 0.2
              ? copper
              : deepCopper
    colors[i3] = c.r
    colors[i3 + 1] = c.g
    colors[i3 + 2] = c.b
  }

  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  geometry.setAttribute('aPhase', new THREE.BufferAttribute(phases, 1))
  geometry.setAttribute('aSize', new THREE.BufferAttribute(sizes, 1))
  geometry.setAttribute('aCluster', new THREE.BufferAttribute(clusters, 1))
  geometry.setAttribute('aClusterOffset', new THREE.BufferAttribute(clusterOffsets, 3))
  geometry.setAttribute('aColor', new THREE.BufferAttribute(colors, 3))
  return geometry
}

function StaticFallback() {
  return (
    <div
      className="relative flex h-full w-full items-center justify-center"
      aria-hidden="true"
    >
      <div className="h-[320px] w-[320px] rounded-full bg-[radial-gradient(circle_at_38%_35%,rgba(255,173,142,0.34),rgba(255,132,94,0.14)_42%,rgba(182,77,48,0.04)_68%,transparent_75%)] sm:h-[440px] sm:w-[440px]" />
      <svg
        viewBox="0 0 360 360"
        className="absolute h-[290px] w-[290px] sm:h-[400px] sm:w-[400px]"
        fill="none"
      >
        <ellipse
          cx="180"
          cy="180"
          rx="132"
          ry="58"
          stroke="#FF845E"
          strokeOpacity="0.52"
          strokeWidth="1.2"
          transform="rotate(-24 180 180)"
        />
        <ellipse
          cx="180"
          cy="180"
          rx="116"
          ry="72"
          stroke="#FFAD8E"
          strokeOpacity="0.4"
          strokeWidth="1"
          transform="rotate(34 180 180)"
        />
        <ellipse
          cx="180"
          cy="180"
          rx="96"
          ry="96"
          stroke="#FFF5ED"
          strokeOpacity="0.16"
          strokeWidth="1"
          strokeDasharray="3 7"
        />
      </svg>
    </div>
  )
}

export default function OrbitSculpture({
  paused,
  scrollProgressRef,
  variant = 'hero',
  className = '',
}: OrbitSculptureProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const pausedRef = useRef(paused)
  const [fallback, setFallback] = useState(false)

  useEffect(() => {
    pausedRef.current = paused
  }, [paused])

  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    let renderer: THREE.WebGLRenderer
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: 'high-performance',
      })
    } catch {
      setFallback(true)
      return
    }

    const closing = variant === 'closing'
    const isMobile = window.innerWidth < 768
    const pixelRatio = Math.min(window.devicePixelRatio || 1, isMobile ? 1.5 : 2)
    const particleCount = closing
      ? isMobile
        ? 2600
        : 6500
      : isMobile
        ? 7500
        : 20000

    renderer.setPixelRatio(pixelRatio)
    renderer.setClearColor(0x000000, 0)
    renderer.setSize(container.clientWidth, container.clientHeight)
    container.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(
      42,
      Math.max(container.clientWidth, 1) / Math.max(container.clientHeight, 1),
      0.1,
      45,
    )
    camera.position.set(0, 0, closing ? 6.1 : 7.3)

    const geometry = buildSculptureGeometry(particleCount, closing)
    const uniforms = {
      uTime: { value: 0 },
      uPixelRatio: { value: pixelRatio },
      uScroll: { value: scrollProgressRef.current },
      uMode: { value: closing ? 1.0 : 0.0 },
    }
    const material = new THREE.ShaderMaterial({
      vertexShader: VERTEX_SHADER,
      fragmentShader: FRAGMENT_SHADER,
      uniforms,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    })

    const knot = new THREE.Points(geometry, material)
    scene.add(knot)

    let dragging = false
    let lastX = 0
    let lastY = 0
    let velX = 0
    let velY = 0
    let userRotX = 0
    let userRotY = 0
    let pointerX = 0
    let pointerY = 0
    let isVisible = true
    let tabHidden = document.hidden

    const onPointerDown = (e: PointerEvent) => {
      if (closing) return
      dragging = true
      lastX = e.clientX
      lastY = e.clientY
    }
    const onPointerMove = (e: PointerEvent) => {
      const rect = container.getBoundingClientRect()
      pointerX = ((e.clientX - rect.left) / Math.max(rect.width, 1) - 0.5) * 2
      pointerY = ((e.clientY - rect.top) / Math.max(rect.height, 1) - 0.5) * 2
      if (!dragging) return
      const dx = e.clientX - lastX
      const dy = e.clientY - lastY
      velY = dx * 0.0045
      velX = dy * 0.0045
      userRotY += velY
      userRotX += velX
      lastX = e.clientX
      lastY = e.clientY
    }
    const onPointerUp = () => {
      dragging = false
    }

    container.addEventListener('pointerdown', onPointerDown)
    window.addEventListener('pointermove', onPointerMove, { passive: true })
    window.addEventListener('pointerup', onPointerUp)

    const onResize = () => {
      if (!container) return
      const width = Math.max(container.clientWidth, 1)
      const height = Math.max(container.clientHeight, 1)
      camera.aspect = width / height
      camera.updateProjectionMatrix()
      renderer.setSize(width, height)
    }
    const resizeObserver = new ResizeObserver(onResize)
    resizeObserver.observe(container)

    const io = new IntersectionObserver(
      (entries) => {
        isVisible = entries[0]?.isIntersecting ?? true
      },
      { threshold: 0.01 },
    )
    io.observe(container)

    const onVisibility = () => {
      tabHidden = document.hidden
    }
    document.addEventListener('visibilitychange', onVisibility)

    let rafId = 0
    let lastNow = performance.now()
    let elapsed = 0
    let smoothedScroll = closing ? 0 : scrollProgressRef.current

    const renderFrame = (now: number) => {
      rafId = requestAnimationFrame(renderFrame)
      const dt = Math.min((now - lastNow) / 1000, 0.05)
      lastNow = now

      if (!isVisible || tabHidden) return
      if (!pausedRef.current) elapsed += dt

      const damp = 1 - Math.exp(-5.5 * dt)
      const targetScroll = closing ? 0 : scrollProgressRef.current
      smoothedScroll += (targetScroll - smoothedScroll) * damp

      if (!dragging) {
        userRotX += velX
        userRotY += velY
        const decay = Math.exp(-5.2 * dt)
        velX *= decay
        velY *= decay
        userRotX *= Math.exp(-0.6 * dt)
      }

      uniforms.uTime.value = elapsed
      uniforms.uScroll.value = smoothedScroll

      const targetRotY =
        elapsed * (closing ? 0.11 : 0.14) +
        userRotY +
        pointerX * 0.14 +
        smoothedScroll * 2.05
      const targetRotX =
        0.28 +
        Math.sin(elapsed * 0.22) * 0.09 +
        userRotX +
        pointerY * 0.09 +
        smoothedScroll * 0.65

      const rotDamp = 1 - Math.exp(-4.8 * dt)
      knot.rotation.y += (targetRotY - knot.rotation.y) * rotDamp
      knot.rotation.x += (targetRotX - knot.rotation.x) * rotDamp
      knot.rotation.z = Math.sin(elapsed * 0.12) * 0.07 + smoothedScroll * 0.18

      const camZ = closing
        ? 6.1
        : 7.3 - Math.sin(smoothedScroll * Math.PI) * 0.9
      camera.position.z += (camZ - camera.position.z) * (1 - Math.exp(-4.2 * dt))

      renderer.render(scene, camera)
    }

    rafId = requestAnimationFrame(renderFrame)

    return () => {
      cancelAnimationFrame(rafId)
      resizeObserver.disconnect()
      io.disconnect()
      document.removeEventListener('visibilitychange', onVisibility)
      container.removeEventListener('pointerdown', onPointerDown)
      window.removeEventListener('pointermove', onPointerMove)
      window.removeEventListener('pointerup', onPointerUp)
      geometry.dispose()
      material.dispose()
      renderer.dispose()
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement)
      }
    }
  }, [scrollProgressRef, variant])

  if (fallback) return <StaticFallback />

  return (
    <div
      ref={containerRef}
      className={`relative h-full w-full select-none ${variant === 'closing'
          ? 'pointer-events-none'
          : 'cursor-grab active:cursor-grabbing touch-pan-y'
        } ${className}`}
      aria-label="Interactive 3D orbital particle sculpture"
      role="img"
    >
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_50%_50%,rgba(255,132,94,0.18),rgba(182,77,48,0.06)_42%,transparent_72%)]"
      />
    </div>
  )
}

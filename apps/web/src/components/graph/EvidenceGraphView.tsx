import type { RecomputeResult } from '@unshwn/contracts'
import { Maximize2, Minus, Plus, RotateCcw } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import {
  deriveEvidenceGraph,
  type GraphEdge,
  type GraphNode,
} from '../../lib/evidence'
import { IconButton } from '../ui/Primitives'

interface EvidenceGraphViewProps {
  result: RecomputeResult
  selectedNodeId: string | null
  onSelectNode: (node: GraphNode | null) => void
}

interface PositionedNode extends GraphNode {
  x: number
  y: number
  w: number
  h: number
}

function layoutGraph(
  nodes: GraphNode[],
  edges: GraphEdge[],
): {
  positioned: PositionedNode[]
  viewBox: { x: number; y: number; w: number; h: number }
  colCenters: { posts: number; clues: number; findings: number }
} {
  const posts = nodes.filter((n) => n.kind === 'post')
  const postOrder = new Map(posts.map((p, i) => [p.id, i]))

  // Deterministic barycenter ordering so clues align naturally with their source posts
  const rawMiddle = nodes.filter((n) => n.kind === 'clue' || n.kind === 'context')
  const middle = [...rawMiddle].sort((a, b) => {
    const score = (node: GraphNode) => {
      const linked = edges
        .filter((e) => e.target === node.id && postOrder.has(e.source))
        .map((e) => postOrder.get(e.source) ?? 0)
      if (linked.length === 0) return Number.MAX_SAFE_INTEGER
      return linked.reduce((sum, v) => sum + v, 0) / linked.length
    }
    const diff = score(a) - score(b)
    return diff !== 0 ? diff : a.id.localeCompare(b.id)
  })
  const inferences = nodes.filter((n) => n.kind === 'inference')

  const colCenters = { posts: 112, clues: 400, findings: 690 }
  const maxRows = Math.max(posts.length, middle.length, inferences.length, 1)
  const contentHeight = Math.max(360, maxRows * 78)

  const placeColumn = (
    items: GraphNode[],
    centerX: number,
    w: number,
    h: number,
  ): PositionedNode[] => {
    if (!items.length) return []
    const gap = Math.min(26, Math.max(14, (contentHeight - items.length * h) / (items.length + 1)))
    const total = items.length * h + (items.length - 1) * gap
    const startY = 44 + (contentHeight - total) / 2
    return items.map((item, i) => ({
      ...item,
      x: centerX - w / 2,
      y: startY + i * (h + gap),
      w,
      h,
    }))
  }

  const positioned = [
    ...placeColumn(posts, colCenters.posts, 172, 58),
    ...placeColumn(middle, colCenters.clues, 224, 62),
    ...placeColumn(inferences, colCenters.findings, 198, 82),
  ]

  // Tight viewBox around actual placed content so the graph fills the canvas
  return {
    positioned,
    viewBox: { x: 0, y: 0, w: 816, h: contentHeight + 68 },
    colCenters,
  }
}

function edgePath(a: PositionedNode, b: PositionedNode): string {
  const x1 = a.x + a.w
  const y1 = a.y + a.h / 2
  const x2 = b.x
  const y2 = b.y + b.h / 2
  const dx = Math.max(46, (x2 - x1) * 0.5)
  return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`
}

function collectRelated(
  selectedId: string | null,
  edges: GraphEdge[],
): { nodes: Set<string>; edges: Set<string> } {
  const nodes = new Set<string>()
  const edgeIds = new Set<string>()
  if (!selectedId) return { nodes, edges: edgeIds }
  nodes.add(selectedId)

  for (let pass = 0; pass < 2; pass++) {
    for (const edge of edges) {
      if (nodes.has(edge.source) || nodes.has(edge.target)) {
        edgeIds.add(edge.id)
        nodes.add(edge.source)
        nodes.add(edge.target)
      }
    }
  }
  return { nodes, edges: edgeIds }
}

function shorten(text: string, max: number): string {
  const chars = [...text]
  return chars.length <= max ? text : `${chars.slice(0, max - 1).join('')}…`
}

export function EvidenceGraphView({
  result,
  selectedNodeId,
  onSelectNode,
}: EvidenceGraphViewProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 760, height: 460 })
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const dragRef = useRef<{ x: number; y: number; px: number; py: number } | null>(null)

  useEffect(() => {
    const el = containerRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect
      if (!rect || rect.width <= 0 || rect.height <= 0) return
      setSize({ width: rect.width, height: rect.height })
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const graph = useMemo(() => deriveEvidenceGraph(result), [result])
  const inferenceTitles = useMemo(
    () =>
      new Map(
        result.inferences.map((inf) => [
          inf.id,
          inf.category
            .split('_')
            .map((w, i) => (i === 0 ? w[0].toUpperCase() + w.slice(1) : w))
            .join(' '),
        ]),
      ),
    [result.inferences],
  )
  const { positioned, viewBox, colCenters } = useMemo(
    () => layoutGraph(graph.nodes, graph.edges),
    [graph.nodes, graph.edges],
  )
  const byId = useMemo(
    () => new Map(positioned.map((n) => [n.id, n])),
    [positioned],
  )
  const related = useMemo(
    () => collectRelated(selectedNodeId, graph.edges),
    [selectedNodeId, graph.edges],
  )

  const resetView = () => {
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }

  const onPointerDown = (e: PointerEvent<SVGSVGElement>) => {
    if ((e.target as Element).closest('[data-graph-node]')) return
    dragRef.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y }
  }
  const onPointerMove = (e: PointerEvent<SVGSVGElement>) => {
    if (!dragRef.current) return
    const scaleX = viewBox.w / Math.max(size.width, 1)
    const scaleY = viewBox.h / Math.max(size.height, 1)
    const scale = Math.max(scaleX, scaleY)
    setPan({
      x: dragRef.current.px + (e.clientX - dragRef.current.x) * scale,
      y: dragRef.current.py + (e.clientY - dragRef.current.y) * scale,
    })
  }
  const onPointerUp = () => {
    dragRef.current = null
  }

  const hasSelection = selectedNodeId !== null && byId.has(selectedNodeId)

  return (
    <div className="relative flex h-full min-h-[380px] flex-col overflow-hidden rounded-2xl border border-[#FFF5ED]/10 bg-[#0B090B]">
      {/* Graph toolbar */}
      <div className="flex shrink-0 items-center justify-between border-b border-[#FFF5ED]/8 px-4 py-2">
        <div className="flex items-center gap-4 font-mono-tech text-[11px] uppercase tracking-[0.06em] text-[#A99C98]">
          <span>{graph.nodes.filter((n) => n.kind === 'post').length} posts</span>
          <span>{graph.nodes.filter((n) => n.kind === 'clue').length} clues</span>
          <span
            className={
              result.inferences.length > 0 ? 'text-[#FF9B96]' : 'text-[#9FCAB1]'
            }
          >
            {result.inferences.length}{' '}
            {result.inferences.length === 1 ? 'finding' : 'findings'}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <IconButton
            label="Zoom out"
            onClick={() => setZoom((z) => Math.max(0.65, Number((z - 0.15).toFixed(2))))}
          >
            <Minus className="h-3.5 w-3.5" />
          </IconButton>
          <span className="w-11 text-center font-mono-tech text-[11px] text-[#C7BAB5]">
            {Math.round(zoom * 100)}%
          </span>
          <IconButton
            label="Zoom in"
            onClick={() => setZoom((z) => Math.min(1.85, Number((z + 0.15).toFixed(2))))}
          >
            <Plus className="h-3.5 w-3.5" />
          </IconButton>
          <IconButton label="Fit graph" onClick={resetView}>
            <Maximize2 className="h-3.5 w-3.5" />
          </IconButton>
          <IconButton label="Clear selection" onClick={() => onSelectNode(null)}>
            <RotateCcw className="h-3.5 w-3.5" />
          </IconButton>
        </div>
      </div>

      {/* Responsive SVG Canvas */}
      <div
        ref={containerRef}
        className="orbit-grid-bg relative min-h-0 flex-1 overflow-hidden"
      >
        {result.inferences.length === 0 && (
          <div className="pointer-events-none absolute right-4 top-4 z-10 rounded-xl border border-[#9FCAB1]/30 bg-[#100E10]/92 px-3.5 py-2 font-mono-tech text-[11px] text-[#9FCAB1]">
            No rules triggered with current selection
          </div>
        )}

        <svg
          viewBox={`${viewBox.x} ${viewBox.y} ${viewBox.w} ${viewBox.h}`}
          preserveAspectRatio="xMidYMid meet"
          className="block h-full w-full cursor-grab active:cursor-grabbing touch-none"
          role="group"
          aria-label="Interactive evidence graph"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerLeave={onPointerUp}
        >
          <g
            transform={`translate(${pan.x}, ${pan.y}) translate(${viewBox.w / 2}, ${viewBox.h / 2}) scale(${zoom}) translate(${-viewBox.w / 2}, ${-viewBox.h / 2})`}
          >
            <text x={colCenters.posts} y={24} textAnchor="middle" fill="#A99C98" fontSize="11" fontFamily="DM Mono, monospace" letterSpacing="1.6">
              SOURCE POSTS
            </text>
            <text x={colCenters.clues} y={24} textAnchor="middle" fill="#A99C98" fontSize="11" fontFamily="DM Mono, monospace" letterSpacing="1.6">
              VALIDATED CLUES
            </text>
            <text x={colCenters.findings} y={24} textAnchor="middle" fill="#A99C98" fontSize="11" fontFamily="DM Mono, monospace" letterSpacing="1.6">
              FINDINGS
            </text>

            {/* Edges */}
            {graph.edges.map((edge) => {
              const from = byId.get(edge.source)
              const to = byId.get(edge.target)
              if (!from || !to) return null
              const active = !hasSelection || related.edges.has(edge.id)
              const stroke =
                edge.kind === 'inference_support'
                  ? '#FF766F'
                  : edge.kind === 'context_support'
                    ? '#FFAD8E'
                    : '#FF845E'
              return (
                <path
                  key={edge.id}
                  d={edgePath(from, to)}
                  fill="none"
                  stroke={stroke}
                  strokeWidth={active ? (edge.kind === 'inference_support' ? 2.4 : 1.9) : 1.1}
                  strokeOpacity={active ? 0.92 : 0.14}
                  className="transition-[stroke-opacity,stroke-width] duration-200"
                />
              )
            })}

            {/* Nodes */}
            {positioned.map((node) => {
              const selected = node.id === selectedNodeId
              const active = !hasSelection || related.nodes.has(node.id)
              const isInference = node.kind === 'inference'
              const isClue = node.kind === 'clue'
              const isContext = node.kind === 'context'
              const fill = isInference
                ? '#2B191B'
                : node.dismissed
                  ? '#151315'
                  : isClue
                    ? '#211D1E'
                    : '#191719'
              const stroke = selected
                ? '#FFD3BC'
                : isInference
                  ? '#FF766F'
                  : node.dismissed
                    ? '#A99C98'
                    : isClue
                      ? '#FF845E'
                      : isContext
                        ? '#FFAD8E'
                        : 'rgba(255,245,237,0.24)'
              const rx = isClue ? 31 : isContext ? 8 : 12

              return (
                <g
                  key={node.id}
                  data-graph-node={node.id}
                  role="button"
                  tabIndex={0}
                  aria-label={`${node.kind}: ${node.label}`}
                  aria-pressed={selected}
                  opacity={active ? (node.dismissed ? 0.55 : 1) : 0.24}
                  className="cursor-pointer outline-none transition-opacity duration-200"
                  onClick={() => onSelectNode(selected ? null : node)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      onSelectNode(selected ? null : node)
                    }
                  }}
                >
                  <title>{node.label}</title>
                  <rect
                    x={node.x}
                    y={node.y}
                    width={node.w}
                    height={node.h}
                    rx={rx}
                    fill={fill}
                    stroke={stroke}
                    strokeWidth={selected ? 2.4 : 1.3}
                    strokeDasharray={node.dismissed ? '4 3' : undefined}
                  />
                  <text
                    x={node.x + 16}
                    y={node.y + 23}
                    fill={
                      isInference
                        ? '#FF9B96'
                        : isClue || isContext
                          ? '#FFD3BC'
                          : '#A99C98'
                    }
                    fontSize="10.5"
                    fontFamily="DM Mono, monospace"
                    letterSpacing="0.8"
                  >
                    {node.kind === 'inference'
                      ? `SEV ${node.severity ?? '?'} / 5`
                      : node.dismissed
                        ? 'DISMISSED'
                        : node.kind.toUpperCase()}
                  </text>
                  <text
                    x={node.x + 16}
                    y={node.y + (isInference ? 48 : 44)}
                    fill="#FFF5ED"
                    fontSize="13"
                    fontWeight="500"
                    fontFamily="Manrope, sans-serif"
                  >
                    {isInference
                      ? shorten(
                          inferenceTitles.get(node.sourceId) ?? node.label,
                          24,
                        )
                      : shorten(node.label, isClue ? 26 : 19)}
                  </text>
                  {isInference && (
                    <text
                      x={node.x + 16}
                      y={node.y + 66}
                      fill="#C7BAB5"
                      fontSize="10.5"
                      fontFamily="DM Mono, monospace"
                    >
                      Cross-post risk
                    </text>
                  )}
                </g>
              )
            })}
          </g>
        </svg>
      </div>

      {/* Legend */}
      <div className="flex shrink-0 flex-wrap items-center gap-x-5 gap-y-1 border-t border-[#FFF5ED]/8 px-4 py-1.5 font-mono-tech text-[10px] uppercase tracking-[0.06em] text-[#A99C98]">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-sm bg-[#FF845E]" /> Occurrence link
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-[#FF766F]" /> Risk support path
        </span>
        <span className="ml-auto hidden sm:inline">
          Drag to pan &middot; Click or Tab + Enter to inspect
        </span>
      </div>
    </div>
  )
}

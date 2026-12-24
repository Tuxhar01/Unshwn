import type { FixPlan, RecomputeResult } from '@unshwn/contracts'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import {
  ArrowDown,
  ArrowRight,
  ArrowUpRight,
  Pause,
  Play,
} from 'lucide-react'
import {
  Suspense,
  lazy,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { Link } from 'react-router-dom'
import { CinematicEvidenceGraph } from '../../components/landing/CinematicEvidenceGraph'
import { InterventionDemo } from '../../components/landing/InterventionDemo'
import { TechnologySection } from '../../components/landing/TechnologySection'
import { LandingNav } from '../../components/navigation/LandingNav'
import { BrandMark } from '../../components/ui/BrandMark'
import { Button, StatusPill } from '../../components/ui/Primitives'
import {
  loadDemoManifest,
  recomputeDemo,
  requestFixPlan,
} from '../../lib/api'
import { getPostImageUrl, type DemoManifest } from '../../lib/demoAssets'

gsap.registerPlugin(ScrollTrigger)

const OrbitSculpture = lazy(
  () => import('../../components/landing/OrbitSculpture'),
)

const POST_LABELS: Record<string, string> = {
  p1: 'Contact card',
  p2: 'Club poster',
  p3: 'Birthday post',
  p4: "Friend's celebration",
  p5: 'Landscape',
}

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

export function LandingPage() {
  const pageRef = useRef<HTMLDivElement>(null)
  const stageRef = useRef<HTMLDivElement>(null)
  const scrollProgressRef = useRef(0)
  const closingProgressRef = useRef(0)
  const [motionPaused, setMotionPaused] = useState(() => prefersReducedMotion())
  const [manifest, setManifest] = useState<DemoManifest | null>(null)
  const [scenario, setScenario] = useState<RecomputeResult | null>(null)
  const [fixPlan, setFixPlan] = useState<FixPlan | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([
      loadDemoManifest('/demo/mira/manifest.json', {
        signal: controller.signal,
      }),
      recomputeDemo({ fixture_id: 'mira' }, { signal: controller.signal }),
      requestFixPlan({ fixture_id: 'mira' }, { signal: controller.signal }),
    ])
      .then(([m, s, f]) => {
        setManifest(m)
        setScenario(s)
        setFixPlan(f)
      })
      .catch(() => {
        // Landing page stays usable even if API is offline.
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const root = pageRef.current
    const stage = stageRef.current
    if (!root || !stage) return
    const reduced = prefersReducedMotion()

    const ctx = gsap.context(() => {
      // Hairline top scroll progress bar
      gsap.fromTo(
        '[data-scroll-bar]',
        { scaleX: 0 },
        {
          scaleX: 1,
          ease: 'none',
          transformOrigin: 'left center',
          scrollTrigger: {
            trigger: root,
            start: 'top top',
            end: 'bottom bottom',
            scrub: true,
          },
        },
      )

      // Continuous scroll driver for the persistent sticky 3D stage (Chapters A–C)
      ScrollTrigger.create({
        trigger: stage,
        start: 'top top',
        end: 'bottom bottom',
        scrub: true,
        onUpdate: (self) => {
          scrollProgressRef.current = self.progress
        },
      })

      if (reduced) return

      // Chapter A: gentle hero copy rise
      gsap.to('[data-hero-copy]', {
        y: -64,
        opacity: 0.4,
        ease: 'none',
        scrollTrigger: {
          trigger: '[data-scene="hero"]',
          start: 'top top',
          end: 'bottom top',
          scrub: true,
        },
      })

      // Persistent stage opacity subtly softens behind Chapters B & C so text stays crisp
      gsap.to('[data-stage-canvas]', {
        opacity: 0.42,
        ease: 'none',
        scrollTrigger: {
          trigger: '[data-scene="posts"]',
          start: 'top 90%',
          end: 'top 25%',
          scrub: true,
        },
      })

      // Chapter B: floating post cards glide in with depth
      gsap.utils.toArray<HTMLElement>('[data-story-card]').forEach((card, i) => {
        gsap.fromTo(
          card,
          { y: 54 + (i % 3) * 18, opacity: 0.15, scale: 0.96 },
          {
            y: 0,
            opacity: 1,
            scale: 1,
            ease: 'power2.out',
            scrollTrigger: {
              trigger: '[data-scene="posts"]',
              start: 'top 85%',
              end: 'center 52%',
              scrub: true,
            },
          },
        )
      })

      // Chapter D: animated tipping-point progress bar + sequential cards
      gsap.fromTo(
        '[data-tipping-rail]',
        { scaleX: 0 },
        {
          scaleX: 1,
          ease: 'none',
          transformOrigin: 'left center',
          scrollTrigger: {
            trigger: '[data-scene="tipping"]',
            start: 'top 76%',
            end: 'center 46%',
            scrub: true,
          },
        },
      )
      gsap.fromTo(
        '[data-tipping-item]',
        { y: 32, opacity: 0.2 },
        {
          y: 0,
          opacity: 1,
          stagger: 0.14,
          ease: 'power2.out',
          scrollTrigger: {
            trigger: '[data-scene="tipping"]',
            start: 'top 80%',
            end: 'center 46%',
            scrub: true,
          },
        },
      )
    }, root)

    const refresh = () => ScrollTrigger.refresh()
    document.fonts?.ready.then(refresh)
    window.addEventListener('resize', refresh)
    return () => {
      window.removeEventListener('resize', refresh)
      ctx.revert()
    }
  }, [scenario])

  const posts = scenario?.posts ?? []
  const primaryFinding = scenario?.inferences[0] ?? null
  const primaryTip = scenario?.tipping_points[0] ?? null
  const supportingPostIds = useMemo(() => {
    const ids = new Set<string>()
    for (const path of scenario?.paths ?? []) {
      for (const pid of path.post_ids) ids.add(pid)
    }
    return ids
  }, [scenario])

  const fallbackPosts = [
    { id: 'p1', order: 1, caption: 'I’m Mira. This is my fictional contact card.' },
    { id: 'p2', order: 2, caption: 'I put my own email on our club poster too.' },
    { id: 'p3', order: 3, caption: '🎂 I’m Mira. I was born on 2001-05-16.' },
    { id: 'p4', order: 4, caption: 'My friend Sol was born on 1999-11-03.' },
    { id: 'p5', order: 5, caption: 'Clouds drifting over a hillside.' },
  ]
  const displayPosts = posts.length ? posts : fallbackPosts
  const triggerIndex = primaryTip
    ? displayPosts.findIndex((p) => p.id === primaryTip.trigger_post_id)
    : -1

  return (
    <div ref={pageRef} className="min-h-screen bg-[#100E10] text-[#FFF5ED]">
      {/* Copper scroll progress hairline */}
      <div
        data-scroll-bar
        aria-hidden="true"
        className="fixed inset-x-0 top-0 z-50 h-[2px] bg-gradient-to-r from-[#B64D30] via-[#FF845E] to-[#FFD3BC]"
      />

      <LandingNav />

      <main>
        {/* PERSISTENT STICKY WEBGL STAGE — SPANS CHAPTERS A, B & C */}
        <div ref={stageRef} className="relative">
          {/* Sticky full-viewport 3D canvas staying onscreen across Chapters A–C */}
          <div
            data-stage-canvas
            className="pointer-events-none sticky top-0 z-0 -mb-[100vh] h-[100dvh] w-full overflow-hidden"
          >
            <div className="absolute inset-0 flex items-center justify-center lg:left-[36%]">
              <div className="pointer-events-auto h-full w-full">
                <Suspense
                  fallback={
                    <div
                      className="flex h-full w-full items-center justify-center"
                      aria-hidden="true"
                    >
                      <div className="h-72 w-72 rounded-full bg-[radial-gradient(circle,rgba(255,132,94,0.22),transparent_70%)]" />
                    </div>
                  }
                >
                  <OrbitSculpture
                    paused={motionPaused}
                    scrollProgressRef={scrollProgressRef}
                  />
                </Suspense>
              </div>
            </div>
          </div>

          {/* CHAPTER A — HERO */}
          <section
            data-scene="hero"
            className="relative z-10 flex min-h-[100dvh] items-center pt-20"
          >
            <div className="mx-auto grid w-full max-w-[1440px] items-center gap-8 px-5 pb-16 sm:px-8 lg:grid-cols-12 lg:px-12 lg:pb-0">
              <div data-hero-copy className="lg:col-span-7 xl:col-span-6">
                <p className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#FFAD8E]">
                  Cross-post privacy
                </p>
                <h1 className="orbit-hero-title mt-5 text-[#FFF5ED]">
                  <span className="block sm:whitespace-nowrap">Hidden in</span>
                  <span className="orbit-copper-text block sm:whitespace-nowrap">
                    plain sight.
                  </span>
                </h1>
                <p className="mt-7 max-w-[44ch] text-[17px] leading-[1.65] text-[#C7BAB5]">
                  One post shares a detail. Another adds context. See what your
                  posts reveal together.
                </p>
                <div className="mt-9 flex flex-wrap items-center gap-4">
                  <Link to="/workspace">
                    <Button size="lg">
                      Explore Mira&apos;s posts
                      <ArrowRight className="h-4 w-4" />
                    </Button>
                  </Link>
                  <a
                    href="#how-it-works"
                    className="inline-flex h-12 items-center gap-2 px-3 text-sm font-medium text-[#C7BAB5] transition-colors hover:text-[#FFF5ED]"
                  >
                    How it works
                    <ArrowDown className="h-3.5 w-3.5 text-[#FF845E]" />
                  </a>
                </div>
                <p className="mt-10 font-mono-tech text-[11px] uppercase tracking-[0.12em] text-[#A99C98]">
                  Fictional demo &middot; saved evidence &middot; no uploads required
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={() => setMotionPaused((prev) => !prev)}
              aria-label={motionPaused ? 'Resume motion' : 'Pause motion'}
              className="absolute bottom-6 right-6 z-20 inline-flex items-center gap-1.5 rounded-full border border-[#FFF5ED]/14 bg-[#191719]/82 px-3.5 py-1.5 font-mono-tech text-[11px] uppercase tracking-[0.06em] text-[#C7BAB5] backdrop-blur-sm transition-colors hover:border-[#FF845E]/45 hover:text-[#FFF5ED] cursor-pointer"
            >
              {motionPaused ? (
                <>
                  <Play className="h-3 w-3 text-[#FF845E]" />
                  Resume
                </>
              ) : (
                <>
                  <Pause className="h-3 w-3 text-[#FF845E]" />
                  Pause
                </>
              )}
            </button>

            <a
              href="#how-it-works"
              aria-label="Scroll to how it works"
              className="absolute bottom-6 left-1/2 hidden -translate-x-1/2 flex-col items-center gap-1.5 text-[#A99C98] transition-colors hover:text-[#FFF5ED] lg:flex"
            >
              <span className="font-mono-tech text-[10px] uppercase tracking-[0.18em]">
                Scroll
              </span>
              <ArrowDown className="h-3.5 w-3.5" />
            </a>
          </section>

          {/* CHAPTER B — INDIVIDUALLY HARMLESS */}
          <section
            id="how-it-works"
            data-scene="posts"
            className="relative z-10 border-t border-[#FFF5ED]/10 py-28 sm:py-36"
          >
            <div className="mx-auto max-w-[1280px] px-5 sm:px-8 lg:px-12">
              <div className="max-w-2xl">
                <p className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#FFAD8E]">
                  Five separate moments
                </p>
                <h2 className="orbit-section-title mt-4 text-[#FFF5ED]">
                  Individually harmless.
                </h2>
                <p className="mt-5 max-w-[54ch] text-[17px] leading-[1.6] text-[#C7BAB5]">
                  A contact card. A birthday. A photo from the weekend. Each
                  tells a small part of the story.
                </p>
              </div>

              <div className="mt-14 grid gap-5 sm:grid-cols-2 lg:grid-cols-5">
                {displayPosts.map((post, index) => {
                  const imgUrl = manifest
                    ? getPostImageUrl(manifest, post.id)
                    : `/demo/mira/posts/${['card.png', 'poster.png', 'cake.png', 'balloons.png', 'landscape.jpg'][index]}`
                  return (
                    <figure
                      key={post.id}
                      data-story-card
                      className={`group flex flex-col overflow-hidden rounded-2xl border border-[#FFF5ED]/12 bg-[#191719]/88 backdrop-blur-md transition-colors duration-300 hover:border-[#FF845E]/45 ${
                        index % 2 === 1 ? 'lg:mt-10' : ''
                      }`}
                    >
                      <div className="flex aspect-[4/3] items-center justify-center overflow-hidden bg-[#0B090B] p-2">
                        {imgUrl && (
                          <img
                            src={imgUrl}
                            alt={`Fictional post ${post.order}: ${POST_LABELS[post.id] ?? post.id}`}
                            className="h-full w-full object-contain transition-transform duration-500 group-hover:scale-[1.03]"
                            loading="lazy"
                          />
                        )}
                      </div>
                      <figcaption className="flex flex-1 flex-col gap-2 border-t border-[#FFF5ED]/8 p-4">
                        <div className="flex items-center justify-between font-mono-tech text-[10px] uppercase tracking-[0.06em] text-[#A99C98]">
                          <span>Post {post.order}</span>
                          <span>{POST_LABELS[post.id] ?? post.id}</span>
                        </div>
                        <p className="text-xs leading-relaxed text-[#C7BAB5]">
                          {post.caption}
                        </p>
                      </figcaption>
                    </figure>
                  )
                })}
              </div>
            </div>
          </section>

          {/* CHAPTER C — HIDDEN CONNECTIONS */}
          <section
            data-scene="connections"
            className="relative z-10 border-t border-[#FFF5ED]/10 py-28 sm:py-36"
          >
            <div className="mx-auto max-w-[1280px] px-5 sm:px-8 lg:px-12">
              <div className="grid items-center gap-12 lg:grid-cols-12">
                <div className="lg:col-span-5">
                  <p className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#FFAD8E]">
                    Compatible evidence
                  </p>
                  <h2 className="orbit-section-title mt-4 text-[#FFF5ED]">
                    Collectively revealing.
                  </h2>
                  <p className="mt-5 max-w-[46ch] text-[16px] leading-[1.65] text-[#C7BAB5]">
                    When two independent posts share Mira&apos;s contact address
                    and a third explicitly states her birth date, those
                    compatible clues combine into an impersonation risk. The
                    friend&apos;s birthday and landscape stay completely
                    separate.
                  </p>
                  {primaryFinding && (
                    <div className="mt-7 rounded-xl border border-[#FF766F]/30 bg-[#1B1214]/90 p-4 backdrop-blur-sm">
                      <StatusPill tone="risk">
                        Severity {primaryFinding.severity} / 5 &middot;{' '}
                        {primaryFinding.evidence_level}
                      </StatusPill>
                      <p className="mt-2.5 text-sm font-medium text-[#FFF5ED]">
                        {primaryFinding.statement}
                      </p>
                    </div>
                  )}
                </div>

                <div className="lg:col-span-7">
                  <CinematicEvidenceGraph
                    supportingCount={
                      supportingPostIds.size > 0 ? supportingPostIds.size : 3
                    }
                  />
                </div>
              </div>
            </div>
          </section>
        </div>

        {/* CHAPTER D — THE TIPPING POINT */}
        <section
          data-scene="tipping"
          className="relative z-10 border-t border-[#FFF5ED]/10 bg-[#100E10] py-24 sm:py-32"
        >
          <div className="mx-auto max-w-[1280px] px-5 sm:px-8 lg:px-12">
            <div className="max-w-4xl">
              <p className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#FFAD8E]">
                Ordered prefix analysis
              </p>
              <h2 className="orbit-section-title mt-4 text-[#FFF5ED] lg:whitespace-nowrap">
                The moment it adds up.
              </h2>
              <p className="mt-5 max-w-[52ch] text-[16px] leading-[1.65] text-[#C7BAB5]">
                Unshwn evaluates every ordered prefix to pinpoint the earliest
                post that completes a risk combination. Earlier posts trigger no
                rules on their own.
              </p>
            </div>

            <div className="relative mt-14">
              <div
                aria-hidden="true"
                className="absolute left-0 right-0 top-[22px] hidden h-px bg-[#FFF5ED]/12 md:block"
              />
              <div
                data-tipping-rail
                aria-hidden="true"
                className="absolute left-0 right-0 top-[21px] hidden h-[2px] bg-gradient-to-r from-[#FFAD8E] via-[#FF845E] to-[#FF766F] md:block"
              />

              <div className="grid gap-5 md:grid-cols-5">
                {displayPosts.map((post, idx) => {
                  const isTrigger = primaryTip?.trigger_post_id === post.id
                  const isAfter = triggerIndex >= 0 && idx > triggerIndex
                  return (
                    <div
                      key={post.id}
                      data-tipping-item
                      className="relative flex flex-col gap-3"
                    >
                      <div className="hidden h-11 items-center md:flex">
                        <span
                          className={`h-3.5 w-3.5 rounded-full border-2 ${
                            isTrigger
                              ? 'border-[#FFD3BC] bg-[#FF766F] shadow-[0_0_0_6px_rgba(255,118,111,0.18)]'
                              : isAfter
                                ? 'border-[#FFF5ED]/25 bg-[#100E10]'
                                : 'border-[#FF845E] bg-[#191719]'
                          }`}
                        />
                      </div>
                      <div
                        className={`flex-1 rounded-2xl border p-4 transition-colors ${
                          isTrigger
                            ? 'border-[#FF766F]/60 bg-[#FF766F]/10'
                            : isAfter
                              ? 'border-[#FFF5ED]/10 bg-[#191719]/55'
                              : 'border-[#FFF5ED]/12 bg-[#191719]'
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-mono-tech text-[11px] text-[#A99C98]">
                            Prefix 1–{post.order}
                          </span>
                          {isTrigger && <StatusPill tone="risk">Trigger</StatusPill>}
                        </div>
                        <p className="mt-2.5 font-display text-base font-semibold text-[#FFF5ED]">
                          {POST_LABELS[post.id] ?? post.id}
                        </p>
                        <p className="mt-1.5 text-xs leading-relaxed text-[#C7BAB5]">
                          {isTrigger
                            ? 'Completes the active identity-risk support path.'
                            : isAfter
                              ? 'Does not alter the active identity finding.'
                              : triggerIndex >= 0
                                ? 'No rules triggered at this prefix.'
                                : 'Evaluated from backend prefixes in the workspace.'}
                        </p>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>
        </section>

        {/* CHAPTER E — MINIMAL INTERVENTION (SIMULATED) */}
        <section
          data-scene="intervention"
          className="relative z-10 border-t border-[#FFF5ED]/10 bg-[#0B090B] py-24 sm:py-32"
        >
          <div className="mx-auto max-w-[1280px] px-5 sm:px-8 lg:px-12">
            <div className="grid items-center gap-12 lg:grid-cols-12">
              <div className="lg:col-span-5">
                <div className="flex items-center gap-3">
                  <p className="font-mono-tech text-xs uppercase tracking-[0.18em] text-[#FFAD8E]">
                    Minimal intervention
                  </p>
                  <StatusPill tone="warning">Simulated</StatusPill>
                </div>
                <h2 className="orbit-section-title mt-4 text-[#FFF5ED]">
                  Change less.
                  <br />
                  Reveal less.
                </h2>
                <p className="mt-5 max-w-[46ch] text-[16px] leading-[1.65] text-[#C7BAB5]">
                  Find the smallest practical change that breaks the connection.
                  Every contact occurrence must be covered—blurring only one post
                  leaves the finding active.
                </p>
                {fixPlan && (
                  <div className="mt-7 space-y-2 border-l border-[#FF845E]/40 pl-4 font-mono-tech text-xs text-[#C7BAB5]">
                    <p className="text-[#FFF5ED]">
                      {fixPlan.actions.length} actions &middot; total cost{' '}
                      {fixPlan.total_cost} (relative content loss)
                    </p>
                    <p>
                      {fixPlan.approximate ? 'Approximate' : 'Exact minimum'} &middot;{' '}
                      verified: false (simulation only)
                    </p>
                  </div>
                )}
              </div>

              <div className="lg:col-span-7">
                <InterventionDemo fixPlan={fixPlan} manifest={manifest} />
              </div>
            </div>
          </div>
        </section>

        <TechnologySection />

        {/* CHAPTER F — ENTER THE PRODUCT (WITH REFINED ORBITAL CROWN) */}
        <section className="relative overflow-hidden border-t border-[#FFF5ED]/10 bg-[#100E10] py-32 sm:py-40">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 flex items-center justify-center opacity-55"
          >
            <div className="h-[460px] w-[460px] sm:h-[580px] sm:w-[580px]">
              <Suspense fallback={null}>
                <OrbitSculpture
                  paused={motionPaused}
                  scrollProgressRef={closingProgressRef}
                  variant="closing"
                />
              </Suspense>
            </div>
          </div>
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_center,rgba(16,14,16,0.72)_0%,rgba(16,14,16,0.28)_42%,transparent_72%)]"
          />

          <div className="relative z-10 mx-auto max-w-[920px] px-5 text-center sm:px-8">
            <p className="font-mono-tech text-xs uppercase tracking-[0.2em] text-[#FFAD8E]">
              Interactive investigation
            </p>
            <h2 className="orbit-section-title mt-5 text-[#FFF5ED]">
              See what others could infer.
            </h2>
            <div className="mt-10 flex flex-col items-center justify-center gap-4 sm:flex-row">
              <Link to="/workspace">
                <Button size="lg">
                  Launch investigation
                  <ArrowUpRight className="h-4 w-4" />
                </Button>
              </Link>
            </div>
            <p className="mt-6 text-sm text-[#A99C98]">
              Explore a fictional example. No personal uploads required.
            </p>
          </div>
        </section>
      </main>

      <footer className="relative z-10 border-t border-[#FFF5ED]/10 bg-[#0B090B] py-10">
        <div className="mx-auto flex max-w-[1440px] flex-col items-start justify-between gap-4 px-5 text-xs text-[#A99C98] sm:flex-row sm:items-center sm:px-8 lg:px-12">
          <BrandMark />
          <p>
            Unshwn v1.2 &middot; ForgeHacks December 2026 &middot; Public demo
            uses fictional saved evidence only.
          </p>
        </div>
      </footer>
    </div>
  )
}

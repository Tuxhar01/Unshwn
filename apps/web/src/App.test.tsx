import { renderToStaticMarkup } from 'react-dom/server'
import { StaticRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { LandingPage } from './features/landing/LandingPage'
import { InvestigationWorkspace } from './features/investigation/InvestigationWorkspace'

describe('Phase 5B routes', () => {
  it('renders the Orbit landing hero copy and workspace CTA', () => {
    const html = renderToStaticMarkup(
      <StaticRouter location="/">
        <LandingPage />
      </StaticRouter>,
    )
    expect(html).toContain('Hidden in')
    expect(html).toContain('plain sight.')
    expect(html).toContain('Explore Mira&#x27;s posts')
    expect(html).toContain('Individually harmless.')
    expect(html).toContain('Collectively revealing.')
    expect(html).toContain('The moment it adds up.')
    expect(html).toContain('Change less.')
    expect(html).toContain('Launch investigation')
    expect(html).toContain('Simulated')
  })

  it('renders the investigation workspace shell with replay separation', () => {
    const html = renderToStaticMarkup(
      <StaticRouter location="/workspace">
        <InvestigationWorkspace />
      </StaticRouter>,
    )
    expect(html).toContain('Fictional scenario')
    expect(html).toContain('Historical replay')
    expect(html).toContain('Source posts')
    expect(html).toContain('Exposure timeline')
  })
})

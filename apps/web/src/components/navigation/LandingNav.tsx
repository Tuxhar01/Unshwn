import { Menu, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { BrandMark } from '../ui/BrandMark'
import { Button, IconButton } from '../ui/Primitives'

export function LandingNav() {
  const [scrolled, setScrolled] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 36)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  return (
    <header
      className={`fixed inset-x-0 top-0 z-40 transition-[background-color,border-color,backdrop-filter] duration-200 ${
        scrolled
          ? 'border-b border-[#FFF5ED]/10 bg-[#100E10]/85 backdrop-blur-md'
          : 'border-b border-transparent bg-transparent'
      }`}
    >
      <div className="mx-auto flex h-18 max-w-[1440px] items-center justify-between px-5 sm:px-8 lg:px-12">
        <Link to="/" aria-label="Unshwn home" className="focus-visible:rounded-md">
          <BrandMark />
        </Link>

        <nav
          aria-label="Primary navigation"
          className="hidden items-center gap-8 md:flex"
        >
          <a
            href="#how-it-works"
            className="text-sm text-[#C7BAB5] transition-colors hover:text-[#FFF5ED]"
          >
            How it works
          </a>
          <a
            href="#technology"
            className="text-sm text-[#C7BAB5] transition-colors hover:text-[#FFF5ED]"
          >
            Technology
          </a>
          <Link to="/workspace">
            <Button size="sm" variant="secondary">
              Explore demo
            </Button>
          </Link>
        </nav>

        <div className="md:hidden">
          <IconButton
            label={menuOpen ? 'Close menu' : 'Open menu'}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((prev) => !prev)}
          >
            {menuOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </IconButton>
        </div>
      </div>

      {menuOpen && (
        <nav
          aria-label="Mobile navigation"
          className="border-b border-[#FFF5ED]/10 bg-[#100E10]/96 px-5 pb-5 pt-2 backdrop-blur-md md:hidden"
        >
          <div className="flex flex-col gap-3">
            <a
              href="#how-it-works"
              onClick={() => setMenuOpen(false)}
              className="py-1.5 text-sm text-[#C7BAB5] hover:text-[#FFF5ED]"
            >
              How it works
            </a>
            <a
              href="#technology"
              onClick={() => setMenuOpen(false)}
              className="py-1.5 text-sm text-[#C7BAB5] hover:text-[#FFF5ED]"
            >
              Technology
            </a>
            <Link to="/workspace" onClick={() => setMenuOpen(false)} className="pt-1">
              <Button size="md" className="w-full">
                Explore demo
              </Button>
            </Link>
          </div>
        </nav>
      )}
    </header>
  )
}

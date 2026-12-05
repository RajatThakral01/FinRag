import { Link } from 'react-router-dom'
import { Logo } from '@/components/layout/Logo'
import { PUBLIC_API_ORIGIN } from '@/lib/api'
import { SITE } from '@/content/site'

export function SiteFooter() {
  return (
    <footer className="border-t border-border">
      <div className="mx-auto grid max-w-6xl gap-8 px-5 py-10 text-sm sm:grid-cols-[1.5fr_1fr_1fr]">
        <div>
          <Logo />
          <p className="mt-3 max-w-sm text-xs leading-5 text-fg-subtle">
            Filing text and financial data come from the U.S. Securities and Exchange Commission’s EDGAR system and are
            public. FinRAG is a research tool, not investment advice.
          </p>
        </div>
        <nav aria-label="Product" className="flex flex-col gap-2 text-fg-muted">
          <p className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Product</p>
          <Link to="/app" className="hover:text-fg">
            Open the app
          </Link>
          <Link to="/app/companies" className="hover:text-fg">
            Companies
          </Link>
          <a href={`${PUBLIC_API_ORIGIN}/docs`} className="hover:text-fg">
            API reference
          </a>
          {SITE.sourceUrl && (
            <a href={SITE.sourceUrl} className="hover:text-fg">
              Source code
            </a>
          )}
        </nav>
        <nav aria-label="Legal" className="flex flex-col gap-2 text-fg-muted">
          <p className="text-xs font-medium tracking-wide text-fg-subtle uppercase">Legal</p>
          <Link to="/privacy" className="hover:text-fg">
            Privacy
          </Link>
          <Link to="/terms" className="hover:text-fg">
            Terms &amp; disclaimer
          </Link>
          <a href="https://www.sec.gov/edgar" className="hover:text-fg">
            Data: SEC EDGAR
          </a>
        </nav>
      </div>
      <div className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-wrap gap-x-6 gap-y-1 px-5 py-4 text-xs text-fg-subtle">
          <span>© {new Date().getFullYear()} FinRAG</span>
          {SITE.builtBy && (
            <span className="sm:ml-auto">
              Designed and built by{' '}
              {SITE.builtByUrl ? (
                <a href={SITE.builtByUrl} className="text-fg-muted hover:text-fg">
                  {SITE.builtBy}
                </a>
              ) : (
                SITE.builtBy
              )}
            </span>
          )}
        </div>
      </div>
    </footer>
  )
}

import type { ReactNode } from 'react'
import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { Logo } from '@/components/layout/Logo'
import { Button } from '@/components/ui/button'
import { SITE } from '@/content/site'
import { SiteFooter } from './SiteFooter'

export function LegalLayout({ title, children }: { title: string; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} — FinRAG`
    return () => {
      document.title = 'FinRAG — verified answers from SEC filings'
    }
  }, [title])
  return (
    <div className="min-h-dvh">
      <header className="border-b border-border">
        <div className="mx-auto flex max-w-6xl items-center px-5 py-3">
          <Logo />
          <Button size="sm" className="ml-auto" asChild>
            <Link to="/app">Open app</Link>
          </Button>
        </div>
      </header>
      <main className="mx-auto max-w-3xl px-5 py-14">
        <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
        <p className="mt-2 text-sm text-fg-subtle">Last updated {SITE.updated}</p>
        <div className="prose-legal mt-10 space-y-8 text-[15px] leading-7 text-fg-muted">{children}</div>
      </main>
      <SiteFooter />
    </div>
  )
}

export function LegalSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold text-fg">{title}</h2>
      <div className="space-y-3">{children}</div>
    </section>
  )
}

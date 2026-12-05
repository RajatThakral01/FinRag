import { Command } from 'cmdk'
import { Building2, GitCompareArrows, Library, MessageSquare, Moon, Plus, Settings, Sun } from 'lucide-react'
import { Dialog as D } from 'radix-ui'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useCompanies, useSessions } from '@/hooks/queries'
import { useTheme } from '@/hooks/useTheme'
import { threadTitle } from '@/lib/format'

export function useCommandPalette() {
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setOpen((o) => !o)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  return { open, setOpen }
}

const item =
  'flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2.5 text-sm text-fg-muted data-[selected=true]:bg-surface-2 data-[selected=true]:text-fg [&_svg]:size-4 [&_svg]:text-fg-subtle'
const group =
  '[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-fg-subtle'

export function CommandPalette({ open, setOpen }: { open: boolean; setOpen: (o: boolean) => void }) {
  const navigate = useNavigate()
  const companies = useCompanies()
  const sessions = useSessions()
  const { theme, toggle } = useTheme()
  const run = (fn: () => void) => {
    setOpen(false)
    fn()
  }
  return (
    <D.Root open={open} onOpenChange={setOpen}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-50 bg-black/40 backdrop-blur-[2px]" />
        <D.Content className="fixed top-[15vh] left-1/2 z-50 w-[min(560px,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-2xl border border-border bg-surface shadow-card focus:outline-none">
          <D.Title className="sr-only">Command palette</D.Title>
          <D.Description className="sr-only">Search companies, threads and actions</D.Description>
          <Command loop>
            <Command.Input
              placeholder="Jump to a company, thread or action…"
              className="h-13 w-full border-b border-border bg-transparent px-4 text-[15px] placeholder:text-fg-subtle focus:outline-none"
            />
            <Command.List className="max-h-[50vh] overflow-y-auto p-2 scrollbar-thin">
              <Command.Empty className="px-3 py-6 text-center text-sm text-fg-subtle">No results.</Command.Empty>
              <Command.Group heading="Actions" className={group}>
                <Command.Item className={item} onSelect={() => run(() => navigate('/app'))}>
                  <Plus /> New research thread
                </Command.Item>
                <Command.Item className={item} onSelect={() => run(() => navigate('/app/compare'))}>
                  <GitCompareArrows /> Compare companies
                </Command.Item>
                <Command.Item className={item} onSelect={() => run(() => navigate('/app/library'))}>
                  <Library /> Library — add a company or upload a document
                </Command.Item>
                <Command.Item className={item} onSelect={() => run(() => navigate('/app/settings'))}>
                  <Settings /> Settings & usage
                </Command.Item>
                <Command.Item className={item} onSelect={() => run(toggle)}>
                  {theme === 'dark' ? <Sun /> : <Moon />} Switch to {theme === 'dark' ? 'light' : 'dark'} theme
                </Command.Item>
              </Command.Group>
              {(companies.data ?? []).length > 0 && (
                <Command.Group heading="Companies" className={group}>
                  {companies.data!.map((c) => (
                    <Command.Item
                      key={c.ticker}
                      value={`${c.ticker} ${c.name}`}
                      className={item}
                      onSelect={() => run(() => navigate(`/app/c/${c.ticker}`))}
                    >
                      <Building2 />
                      <span className="w-12 font-mono text-xs font-semibold text-accent">{c.ticker}</span>
                      <span className="truncate">{c.name}</span>
                    </Command.Item>
                  ))}
                </Command.Group>
              )}
              {(sessions.data ?? []).length > 0 && (
                <Command.Group heading="Threads" className={group}>
                  {sessions.data!.slice(0, 20).map((s) => (
                    <Command.Item
                      key={s.session_id}
                      value={`${s.title ?? 'Untitled'} ${s.session_id}`}
                      className={item}
                      onSelect={() => run(() => navigate(`/app/s/${s.session_id}`))}
                    >
                      <MessageSquare /> <span className="truncate">{threadTitle(s.title)}</span>
                    </Command.Item>
                  ))}
                </Command.Group>
              )}
            </Command.List>
          </Command>
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}

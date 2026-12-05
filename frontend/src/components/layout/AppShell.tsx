import {
  Activity,
  Building2,
  GitCompareArrows,
  Library,
  Menu as MenuIcon,
  MessageSquarePlus,
  Moon,
  MoreHorizontal,
  Pencil,
  Search,
  Settings,
  Sun,
  Trash2,
  UserRound,
} from 'lucide-react'
import { Dialog as D } from 'radix-ui'
import { lazy, Suspense, type ReactNode, useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom'
import { EvidenceProvider, useEvidence } from '@/hooks/evidence'
import { useDeleteSession, useMe, useRenameSession, useSessions } from '@/hooks/queries'
import { useTheme } from '@/hooks/useTheme'
import { useAsk } from '@/hooks/ask'
import { Button } from '@/components/ui/button'
import { Dialog, Menu, MenuItem, Tip } from '@/components/ui/overlay'
import { Input, Kbd, Skeleton } from '@/components/ui/primitives'
import { useToast } from '@/components/ui/toast'
import { cn, relativeTime } from '@/lib/utils'
import { isUnreachable } from '@/lib/api'
import { threadTitle } from '@/lib/format'
import { CommandPalette, useCommandPalette } from './CommandPalette'
import { Logo } from './Logo'
import { RouteErrorBoundary } from './RouteErrorBoundary'

const EvidencePanel = lazy(() =>
  import('@/components/evidence/EvidencePanel').then((m) => ({ default: m.EvidencePanel })),
)

const NAV = [
  { to: '/app/companies', label: 'Companies', icon: Building2 },
  { to: '/app/compare', label: 'Compare', icon: GitCompareArrows },
  { to: '/app/library', label: 'Library', icon: Library },
]

function NavItem({
  to,
  icon: Icon,
  children,
  end,
}: {
  to: string
  icon: typeof Building2
  children: ReactNode
  end?: boolean
}) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        cn(
          'flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors [&_svg]:size-4',
          isActive ? 'bg-surface-2 font-medium text-fg' : 'text-fg-muted hover:bg-surface-2/70 hover:text-fg',
        )
      }
    >
      <Icon aria-hidden /> {children}
    </NavLink>
  )
}

function ThreadList({ onNavigate }: { onNavigate?: () => void }) {
  const sessions = useSessions()
  const { pending } = useAsk()
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const rename = useRenameSession()
  const remove = useDeleteSession()
  const { toast } = useToast()
  const [editing, setEditing] = useState<{ id: string; title: string } | null>(null)

  if (sessions.isLoading)
    return (
      <div className="space-y-2 px-2.5">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-7 w-full" />
        ))}
      </div>
    )
  const list = sessions.data ?? []
  if (!list.length) return <p className="px-2.5 text-[13px] text-fg-subtle">Your research threads will appear here.</p>

  return (
    <>
      <ul className="space-y-0.5">
        {list.map((s) => {
          const active = s.session_id === sessionId
          const busy = Boolean(pending[s.session_id] && !pending[s.session_id].error)
          return (
            <li key={s.session_id} className="group relative">
              <NavLink
                to={`/app/s/${s.session_id}`}
                onClick={onNavigate}
                className={cn(
                  'flex items-center gap-2 rounded-lg py-1.5 pr-8 pl-2.5 text-[13px] transition-colors',
                  active ? 'bg-surface-2 text-fg' : 'text-fg-muted hover:bg-surface-2/70 hover:text-fg',
                )}
              >
                {busy && (
                  <span className="size-1.5 shrink-0 animate-pulse-dot rounded-full bg-accent" aria-label="Answering" />
                )}
                <span className="truncate" title={threadTitle(s.title, pending[s.session_id]?.question)}>
                  {threadTitle(s.title, pending[s.session_id]?.question)}
                </span>
                <span className="ml-auto shrink-0 text-[11px] text-fg-subtle group-hover:hidden">
                  {relativeTime(s.last_active)}
                </span>
              </NavLink>
              <div className="absolute top-1/2 right-1 hidden -translate-y-1/2 group-focus-within:block group-hover:block">
                <Menu
                  trigger={
                    <button
                      className="rounded-md p-1 text-fg-subtle hover:bg-surface-3 hover:text-fg"
                      aria-label={`Thread options for ${threadTitle(s.title, pending[s.session_id]?.question)}`}
                    >
                      <MoreHorizontal className="size-4" />
                    </button>
                  }
                >
                  <MenuItem onSelect={() => setEditing({ id: s.session_id, title: s.title ?? '' })}>
                    <Pencil /> Rename
                  </MenuItem>
                  <MenuItem
                    danger
                    onSelect={() =>
                      remove.mutate(s.session_id, {
                        onSuccess: () => {
                          if (active) navigate('/app')
                          toast({ tone: 'success', title: 'Thread deleted' })
                        },
                      })
                    }
                  >
                    <Trash2 /> Delete
                  </MenuItem>
                </Menu>
              </div>
            </li>
          )
        })}
      </ul>
      <Dialog open={Boolean(editing)} onOpenChange={(o) => !o && setEditing(null)} title="Rename thread">
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (!editing?.title.trim()) return
            rename.mutate({ id: editing.id, title: editing.title.trim() }, { onSuccess: () => setEditing(null) })
          }}
          className="space-y-4"
        >
          <Input
            autoFocus
            value={editing?.title ?? ''}
            onChange={(e) => setEditing((x) => x && { ...x, title: e.target.value })}
            maxLength={120}
            aria-label="Thread title"
          />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => setEditing(null)}>
              Cancel
            </Button>
            <Button type="submit" disabled={rename.isPending}>
              Save
            </Button>
          </div>
        </form>
      </Dialog>
    </>
  )
}

function Sidebar({ onNavigate, onSearch }: { onNavigate?: () => void; onSearch: () => void }) {
  const me = useMe()
  const { theme, toggle } = useTheme()
  const navigate = useNavigate()
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-4 pt-4 pb-3">
        <Logo to="/" />
        <Tip content={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}>
          <Button variant="ghost" size="icon-sm" onClick={toggle} aria-label="Toggle theme">
            {theme === 'dark' ? <Sun /> : <Moon />}
          </Button>
        </Tip>
      </div>
      <div className="space-y-1 px-3">
        <Button
          className="w-full justify-start"
          onClick={() => {
            navigate('/app')
            onNavigate?.()
          }}
        >
          <MessageSquarePlus /> New research
        </Button>
        <button
          onClick={onSearch}
          className="flex w-full items-center gap-2.5 rounded-lg border border-border px-2.5 py-1.5 text-[13px] text-fg-subtle hover:border-border-strong hover:text-fg-muted"
        >
          <Search className="size-4" aria-hidden /> Search
          <span className="ml-auto">
            <Kbd>⌘K</Kbd>
          </span>
        </button>
      </div>
      <nav className="mt-4 space-y-0.5 px-3" aria-label="Main" onClick={onNavigate}>
        {NAV.map((n) => (
          <NavItem key={n.to} to={n.to} icon={n.icon}>
            {n.label}
          </NavItem>
        ))}
        {me.data?.role === 'admin' && (
          <NavItem to="/app/admin" icon={Activity}>
            Operations
          </NavItem>
        )}
      </nav>
      <div className="mt-5 min-h-0 flex-1 overflow-y-auto px-3 pb-3 scrollbar-thin">
        <p className="mb-1.5 px-2.5 text-xs font-medium text-fg-subtle">Threads</p>
        <ThreadList onNavigate={onNavigate} />
      </div>
      <div className="border-t border-border p-3" onClick={onNavigate}>
        <NavLink
          to="/app/settings"
          className={({ isActive }) =>
            cn(
              'flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm hover:bg-surface-2',
              isActive && 'bg-surface-2',
            )
          }
        >
          <span className="flex size-7 items-center justify-center rounded-full bg-accent-soft text-accent">
            <UserRound className="size-4" aria-hidden />
          </span>
          <span className="min-w-0 flex-1">
            {!me.data && isUnreachable(me.error) ? (
              <>
                <span className="block truncate text-[13px] font-medium text-warn">Can't reach the server</span>
                <span className="block text-[11px] text-fg-subtle">Your account is fine; reconnecting</span>
              </>
            ) : (
              <>
                <span className="block truncate text-[13px] font-medium">
                  {me.data?.email ?? (me.data ? 'Guest' : '…')}
                </span>
                <span className="block text-[11px] text-fg-subtle">
                  {me.data?.kind === 'account'
                    ? me.data.role === 'admin'
                      ? 'Admin'
                      : 'Account'
                    : me.data
                      ? 'Sign in to keep your work'
                      : ''}
                </span>
              </>
            )}
          </span>
          <Settings className="size-4 text-fg-subtle" aria-hidden />
        </NavLink>
      </div>
    </div>
  )
}

function Shell() {
  const palette = useCommandPalette()
  const { target, close } = useEvidence()
  const [drawer, setDrawer] = useState(false)
  const location = useLocation()
  const [wide, setWide] = useState(() => window.matchMedia('(min-width: 1024px)').matches)

  useEffect(() => {
    const mq = window.matchMedia('(min-width: 1024px)')
    const on = () => setWide(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])

  // close the evidence panel when leaving a page
  useEffect(() => close(), [location.pathname, close])

  return (
    <div className="flex h-dvh overflow-hidden">
      {/* first focusable elements: skip the sidebar (D-17) */}
      <div className="no-print">
        <a href="#main" className="skip-link">
          Skip to content
        </a>
        {location.pathname.startsWith('/app/s/') && (
          <a href="#thread-messages" className="skip-link">
            Skip to answers
          </a>
        )}
      </div>
      <aside className="no-print hidden w-[264px] shrink-0 border-r border-border bg-surface md:block">
        <Sidebar onSearch={() => palette.setOpen(true)} />
      </aside>

      <D.Root open={drawer} onOpenChange={setDrawer}>
        <D.Portal>
          <D.Overlay className="fixed inset-0 z-40 bg-black/40 md:hidden" />
          <D.Content className="fixed inset-y-0 left-0 z-50 w-[280px] border-r border-border bg-surface shadow-card md:hidden">
            <D.Title className="sr-only">Navigation</D.Title>
            <D.Description className="sr-only">Threads and pages</D.Description>
            <Sidebar onNavigate={() => setDrawer(false)} onSearch={() => (setDrawer(false), palette.setOpen(true))} />
          </D.Content>
        </D.Portal>
      </D.Root>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="no-print flex items-center gap-2 border-b border-border bg-surface px-3 py-2 md:hidden">
          <Button variant="ghost" size="icon" onClick={() => setDrawer(true)} aria-label="Open navigation">
            <MenuIcon />
          </Button>
          <Logo to="/app" />
          <Button
            variant="ghost"
            size="icon"
            className="ml-auto"
            onClick={() => palette.setOpen(true)}
            aria-label="Search"
          >
            <Search />
          </Button>
        </header>
        <div className="flex min-h-0 flex-1">
          <main id="main" tabIndex={-1} className="min-w-0 flex-1 overflow-y-auto scrollbar-thin focus:outline-none">
            <RouteErrorBoundary key={location.pathname}>
              <Outlet />
            </RouteErrorBoundary>
          </main>
          {target && wide && (
            <div className="no-print w-[min(460px,40vw)] shrink-0 animate-fade-in border-l border-border">
              <Suspense fallback={null}>
                <EvidencePanel />
              </Suspense>
            </div>
          )}
        </div>
      </div>

      {target && !wide && (
        <D.Root open onOpenChange={(o) => !o && close()}>
          <D.Portal>
            <D.Overlay className="fixed inset-0 z-40 bg-black/40" />
            <D.Content className="fixed inset-x-0 bottom-0 z-50 h-[82dvh] overflow-hidden rounded-t-2xl border-t border-border bg-surface shadow-card focus:outline-none">
              <D.Title className="sr-only">Evidence</D.Title>
              <D.Description className="sr-only">The cited source passage</D.Description>
              <div className="mx-auto mt-2 h-1 w-10 rounded-full bg-border-strong" aria-hidden />
              <Suspense fallback={null}>
                <EvidencePanel />
              </Suspense>
            </D.Content>
          </D.Portal>
        </D.Root>
      )}

      <CommandPalette open={palette.open} setOpen={palette.setOpen} />
    </div>
  )
}

export function AppShell() {
  return (
    <EvidenceProvider>
      <Shell />
    </EvidenceProvider>
  )
}

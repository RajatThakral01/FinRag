import { Copy, KeyRound, LogOut, Monitor, Moon, Sun, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Dialog } from '@/components/ui/overlay'
import { Button } from '@/components/ui/button'
import { Badge, Card, ErrorState, Input, Label, PageHeader, Skeleton } from '@/components/ui/primitives'
import { useToast } from '@/components/ui/toast'
import { useApiKeyMutations, useApiKeys, useAuth, useDeleteMe, useMe, useUsage } from '@/hooks/queries'
import { setTheme, useTheme } from '@/hooks/useTheme'
import { PUBLIC_API_ORIGIN, errorMessage, isUnreachable } from '@/lib/api'
import { formatCost } from '@/lib/format'
import { cn, relativeTime } from '@/lib/utils'

function Section({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="font-semibold">{title}</h2>
      {description && <p className="mt-1 text-[13px] text-fg-muted">{description}</p>}
      <div className="mt-5">{children}</div>
    </Card>
  )
}

function AuthForm() {
  const [mode, setMode] = useState<'register' | 'login'>('register')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const { register, login } = useAuth()
  const { toast } = useToast()
  const m = mode === 'register' ? register : login
  const submit = (e: FormEvent) => {
    e.preventDefault()
    m.mutate(
      { email, password },
      {
        onSuccess: () =>
          toast({
            tone: 'success',
            title: mode === 'register' ? 'Account created' : 'Signed in',
            description: 'Your threads and documents came with you.',
          }),
      },
    )
  }
  return (
    <form onSubmit={submit} className="max-w-sm space-y-4">
      <div className="flex gap-1 rounded-lg bg-surface-2 p-1 text-sm" role="tablist">
        {(['register', 'login'] as const).map((k) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={mode === k}
            onClick={() => setMode(k)}
            className={cn(
              'flex-1 rounded-md py-1.5 font-medium',
              mode === k ? 'bg-surface shadow-sm' : 'text-fg-muted',
            )}
          >
            {k === 'register' ? 'Create account' : 'Sign in'}
          </button>
        ))}
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="email">Email</Label>
        <Input
          id="email"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="password">Password</Label>
        <Input
          id="password"
          type="password"
          autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
          minLength={8}
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        {mode === 'register' && <p className="text-xs text-fg-subtle">At least 8 characters.</p>}
      </div>
      {m.isError && (
        <p role="alert" className="text-sm text-bad">
          {errorMessage(m.error)}
        </p>
      )}
      <Button type="submit" disabled={m.isPending} className="w-full">
        {mode === 'register' ? 'Create account' : 'Sign in'}
      </Button>
    </form>
  )
}

function Account() {
  const me = useMe()
  const { logout } = useAuth()
  if (me.isLoading) return <Skeleton className="h-40" />
  const u = me.data
  if (!u || u.kind === 'anonymous')
    return (
      <Section
        title="Account"
        description="You're using FinRAG as a guest. Create a free account to keep your threads across devices, get a higher daily limit and use API keys."
      >
        <AuthForm />
      </Section>
    )
  return (
    <Section title="Account">
      <div className="flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1">
          <p className="font-medium">{u.email}</p>
          <div className="mt-1 flex gap-2">
            <Badge tone={u.role === 'admin' ? 'accent' : 'neutral'}>{u.role === 'admin' ? 'Admin' : 'Member'}</Badge>
            {u.can_ingest && <Badge tone="neutral">Can add companies</Badge>}
          </div>
        </div>
        <Button variant="outline" onClick={() => logout.mutate()} disabled={logout.isPending}>
          <LogOut /> Sign out
        </Button>
      </div>
    </Section>
  )
}

function Usage() {
  const usage = useUsage()
  const u = usage.data
  const pct = u?.quota ? Math.min(100, (u.questions_today / u.quota) * 100) : 0
  return (
    <Section title="Usage today" description="Limits reset at midnight UTC.">
      {!u ? (
        <Skeleton className="h-12" />
      ) : (
        <div className="space-y-3">
          <div className="flex items-baseline justify-between text-sm tabular">
            <span>
              <b className="text-2xl font-semibold">{u.questions_today}</b>
              <span className="text-fg-muted"> {u.quota ? `of ${u.quota} questions` : 'questions (unlimited)'}</span>
            </span>
            <span className="text-fg-subtle">{formatCost(u.cost_today_usd)} in model usage</span>
          </div>
          {u.quota !== null && (
            <div
              className="h-2 overflow-hidden rounded-full bg-surface-3"
              role="progressbar"
              aria-valuenow={u.questions_today}
              aria-valuemax={u.quota ?? undefined}
              aria-label="Daily questions used"
            >
              <div
                className={cn('h-full rounded-full', pct >= 90 ? 'bg-warn' : 'bg-accent')}
                style={{ width: `${pct}%` }}
              />
            </div>
          )}
        </div>
      )}
    </Section>
  )
}

function ApiKeys() {
  const me = useMe()
  const isAccount = me.data?.kind === 'account'
  const keys = useApiKeys(isAccount)
  const { create, remove } = useApiKeyMutations()
  const [name, setName] = useState('')
  const [created, setCreated] = useState<string | null>(null)
  const { toast } = useToast()
  const example = `curl -X POST ${PUBLIC_API_ORIGIN}/api/v1/sessions -H "Authorization: Bearer ${created ?? 'frk_…'}"`
  return (
    <Section
      title="API keys"
      description="Use FinRAG from scripts and notebooks. Every endpoint in the web app is available over the API."
    >
      {!isAccount ? (
        <p className="text-sm text-fg-muted">Create an account to use API keys.</p>
      ) : (
        <div className="space-y-4">
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              create.mutate(name.trim() || 'default', {
                onSuccess: (k) => {
                  setCreated(k.key)
                  setName('')
                },
                onError: (e) => toast({ tone: 'error', title: "Couldn't create key", description: errorMessage(e) }),
              })
            }}
          >
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Key name, e.g. research-notebook"
              maxLength={80}
              aria-label="Key name"
            />
            <Button type="submit" disabled={create.isPending}>
              <KeyRound /> Create
            </Button>
          </form>
          {created && (
            <div className="rounded-xl border border-good/30 bg-good-soft/50 p-4 text-sm">
              <p className="font-medium">Copy your key now — it won't be shown again.</p>
              <div className="mt-2 flex items-center gap-2">
                <code className="min-w-0 flex-1 truncate rounded-md bg-surface px-2.5 py-1.5 font-mono text-xs">
                  {created}
                </code>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    navigator.clipboard?.writeText(created).then(() => toast({ tone: 'success', title: 'Key copied' }))
                  }
                >
                  <Copy /> Copy
                </Button>
              </div>
              <pre className="mt-3 overflow-x-auto rounded-md bg-surface p-2.5 font-mono text-[11px] text-fg-muted">
                {example}
              </pre>
            </div>
          )}
          {(keys.data ?? []).length > 0 && (
            <ul className="divide-y divide-border rounded-xl border border-border">
              {keys.data!.map((k) => (
                <li key={k.id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
                  <KeyRound className="size-4 text-fg-subtle" aria-hidden />
                  <span className="font-medium">{k.name}</span>
                  <code className="font-mono text-xs text-fg-subtle">{k.prefix}…</code>
                  <span className="ml-auto text-xs text-fg-subtle">
                    {k.last_used ? `used ${relativeTime(k.last_used)}` : 'never used'}
                  </span>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    onClick={() => remove.mutate(k.id)}
                    aria-label={`Revoke ${k.name}`}
                  >
                    <Trash2 />
                  </Button>
                </li>
              ))}
            </ul>
          )}
          <p className="text-xs text-fg-subtle">
            Reference:{' '}
            <a
              href={`${PUBLIC_API_ORIGIN}/docs`}
              target="_blank"
              rel="noreferrer"
              className="text-accent hover:underline"
            >
              interactive API docs
            </a>
          </p>
        </div>
      )}
    </Section>
  )
}

function Appearance() {
  const { theme } = useTheme()
  const opts = [
    { k: 'light' as const, label: 'Light', icon: Sun },
    { k: 'dark' as const, label: 'Dark', icon: Moon },
  ]
  return (
    <Section title="Appearance">
      <div className="flex gap-2">
        {opts.map((o) => (
          <button
            key={o.k}
            onClick={() => setTheme(o.k)}
            aria-pressed={theme === o.k}
            className={cn(
              'flex items-center gap-2 rounded-lg border px-4 py-2 text-sm',
              theme === o.k ? 'border-accent bg-accent-soft text-accent' : 'border-border text-fg-muted hover:text-fg',
            )}
          >
            <o.icon className="size-4" aria-hidden /> {o.label}
          </button>
        ))}
        <button
          onClick={() => setTheme(window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')}
          className="flex items-center gap-2 rounded-lg border border-border px-4 py-2 text-sm text-fg-muted hover:text-fg"
        >
          <Monitor className="size-4" aria-hidden /> Match system
        </button>
      </div>
    </Section>
  )
}

function DeleteData() {
  const me = useMe()
  const del = useDeleteMe()
  const { toast } = useToast()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [confirm, setConfirm] = useState('')
  const account = me.data?.kind === 'account'
  const word = 'delete'
  return (
    <Section
      title="Delete my data"
      description={
        account
          ? 'Permanently delete your account, threads, answers, uploaded documents and API keys.'
          : 'Permanently delete this browser’s threads, answers and uploaded documents.'
      }
    >
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-0 flex-1 text-sm text-fg-muted">
          This can’t be undone. See the{' '}
          <Link to="/privacy" className="text-accent hover:underline">
            privacy page
          </Link>{' '}
          for what is stored.
        </p>
        <Button variant="danger" onClick={() => setOpen(true)}>
          <Trash2 /> Delete everything
        </Button>
      </div>
      <Dialog
        open={open}
        onOpenChange={(o) => {
          setOpen(o)
          setConfirm('')
        }}
        title={account ? 'Delete your account and all data?' : 'Delete all your data?'}
        description={`Type “${word}” to confirm. Shared links to your threads stop working.`}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            del.mutate(undefined, {
              onSuccess: (r) => {
                setOpen(false)
                toast({
                  tone: 'success',
                  title: 'Your data was deleted',
                  description: `${r.threads} thread${r.threads === 1 ? '' : 's'} and ${r.documents} document${r.documents === 1 ? '' : 's'} removed.`,
                })
                navigate('/')
              },
              onError: (err) => toast({ tone: 'error', title: 'Couldn’t delete', description: errorMessage(err) }),
            })
          }}
          className="mt-4 space-y-4"
        >
          <Input value={confirm} onChange={(e) => setConfirm(e.target.value)} aria-label="Confirmation" autoFocus />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" disabled={confirm.trim().toLowerCase() !== word || del.isPending}>
              Delete permanently
            </Button>
          </div>
        </form>
      </Dialog>
    </Section>
  )
}

export default function Settings() {
  const me = useMe()
  if (!me.data && isUnreachable(me.error))
    // never show a signed-in user the guest sign-up form because the API is down (D-13)
    return (
      <div>
        <PageHeader title="Settings" />
        <ErrorState
          message="Can't reach the FinRAG server, so your settings can't be shown. Your account and threads are unaffected."
          onRetry={() => me.refetch()}
        />
      </div>
    )
  return (
    <div>
      <PageHeader title="Settings" />
      <div className="mx-auto max-w-3xl space-y-5 p-6 md:p-8">
        <Account />
        <Usage />
        <ApiKeys />
        <Appearance />
        <DeleteData />
      </div>
    </div>
  )
}

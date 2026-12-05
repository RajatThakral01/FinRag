import { Download, Link2, MoreHorizontal, Printer, Star, StarOff, Trash2, Link2Off } from 'lucide-react'
import { useEffect, useMemo, useRef } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { AnswerCard, PendingCard } from '@/components/answer/AnswerCard'
import { Composer } from '@/components/composer/Composer'
import { Button } from '@/components/ui/button'
import { Menu, MenuItem, MenuSeparator } from '@/components/ui/overlay'
import { EmptyState, Skeleton } from '@/components/ui/primitives'
import { useToast } from '@/components/ui/toast'
import { useAsk } from '@/hooks/ask'
import {
  useAttachDocuments,
  useCompanies,
  useDeleteSession,
  useFeatureSession,
  useMe,
  useSessionDocuments,
  useSessions,
  useShareSession,
  useTurns,
} from '@/hooks/queries'
import { fromTurn, threadToMarkdown } from '@/lib/answer'
import { errorMessage } from '@/lib/api'
import { suggestFollowups } from '@/lib/followups'
import { download } from '@/lib/utils'
import { threadTitle } from '@/lib/format'

export default function Thread() {
  const { sessionId = '' } = useParams()
  const navigate = useNavigate()
  const turns = useTurns(sessionId)
  const sessions = useSessions()
  const companies = useCompanies()
  const docs = useSessionDocuments(sessionId)
  const attach = useAttachDocuments(sessionId)
  const share = useShareSession()
  const remove = useDeleteSession()
  const feature = useFeatureSession()
  const me = useMe()
  const { pending, ask, dismiss } = useAsk()
  const { toast } = useToast()
  const bottom = useRef<HTMLDivElement>(null)

  const session = sessions.data?.find((s) => s.session_id === sessionId)
  const answers = useMemo(() => (turns.data ?? []).map(fromTurn), [turns.data])
  const live = pending[sessionId]
  const busy = Boolean(live && !live.error)
  const title = threadTitle(session?.title, answers[0]?.question ?? live?.question)

  const hasLive = Boolean(live)
  useEffect(() => {
    const cards = bottom.current?.parentElement?.querySelectorAll('article')
    cards?.[cards.length - 1]?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [answers.length, hasLive])

  const last = answers.at(-1)
  const followups = last
    ? suggestFollowups({
        question: last.resolvedQuestion || last.question,
        tickers: last.tickers,
        route: last.route,
        answerSource: last.source,
        hasChart: Boolean(last.chart),
        allTickers: (companies.data ?? []).map((c) => c.ticker),
      })
    : []

  function send(q: string) {
    if (live?.error) dismiss(sessionId)
    void ask(sessionId, q)
  }

  async function copyShareLink() {
    try {
      const token = await share.mutateAsync({ id: sessionId, share: true })
      const url = `${window.location.origin}/shared/${token}`
      await navigator.clipboard?.writeText(url).catch(() => {})
      toast({ tone: 'success', title: 'Share link copied', description: 'Anyone with the link can read this thread.' })
    } catch (e) {
      toast({ tone: 'error', title: "Couldn't create a link", description: errorMessage(e) })
    }
  }

  if (turns.isError)
    return (
      <EmptyState
        title="Thread not found"
        description="It may have been deleted, or it belongs to another account."
        action={<Button onClick={() => navigate('/app')}>Start a new thread</Button>}
      />
    )

  return (
    <div className="flex min-h-full flex-col">
      <div className="no-print sticky top-0 z-10 flex items-center gap-3 border-b border-border bg-bg/85 px-4 py-2.5 backdrop-blur sm:px-6">
        <h1 className="min-w-0 flex-1 truncate text-sm font-medium">{title}</h1>
        <Menu
          trigger={
            <Button variant="ghost" size="icon-sm" aria-label="Thread actions">
              <MoreHorizontal />
            </Button>
          }
        >
          <MenuItem onSelect={copyShareLink}>
            <Link2 /> {session?.shared ? 'Copy share link' : 'Create share link'}
          </MenuItem>
          {session?.shared && (
            <MenuItem
              onSelect={() =>
                share.mutate(
                  { id: sessionId, share: false },
                  { onSuccess: () => toast({ tone: 'success', title: 'Link revoked' }) },
                )
              }
            >
              <Link2Off /> Revoke share link
            </MenuItem>
          )}
          <MenuItem
            onSelect={() =>
              download(
                `${
                  title
                    .slice(0, 40)
                    .replace(/[^\w]+/g, '-')
                    .toLowerCase() || 'thread'
                }.md`,
                threadToMarkdown(title, answers),
                'text/markdown',
              )
            }
          >
            <Download /> Export Markdown
          </MenuItem>
          {me.data?.role === 'admin' && (
            <MenuItem
              onSelect={() =>
                feature.mutate(
                  { id: sessionId, feature: !session?.featured },
                  {
                    onSuccess: () =>
                      toast({
                        tone: 'success',
                        title: session?.featured ? 'Removed from the landing page' : 'Featured on the landing page',
                        description: session?.featured
                          ? undefined
                          : 'Its first verified answer is shown on the home page (the thread is now shared).',
                      }),
                    onError: (e) => toast({ tone: 'error', title: 'Couldn’t update', description: errorMessage(e) }),
                  },
                )
              }
            >
              {session?.featured ? <StarOff /> : <Star />}
              {session?.featured ? 'Remove from landing page' : 'Feature on landing page'}
            </MenuItem>
          )}
          <MenuItem onSelect={() => window.print()}>
            <Printer /> Print / save as PDF
          </MenuItem>
          <MenuSeparator />
          <MenuItem danger onSelect={() => remove.mutate(sessionId, { onSuccess: () => navigate('/app') })}>
            <Trash2 /> Delete thread
          </MenuItem>
        </Menu>
      </div>

      <div
        id="thread-messages"
        tabIndex={-1}
        aria-label="Answers"
        className="mx-auto w-full max-w-3xl flex-1 space-y-5 px-4 py-6 focus:outline-none sm:px-6"
      >
        {turns.isLoading ? (
          <div className="space-y-3 rounded-2xl border border-border bg-surface p-6">
            <Skeleton className="h-5 w-2/3" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-5/6" />
            <Skeleton className="h-4 w-1/2" />
          </div>
        ) : (
          answers.map((a, i) => (
            <AnswerCard
              key={a.key}
              answer={a}
              followups={i === answers.length - 1 && !live ? followups : undefined}
              onFollowup={send}
            />
          ))
        )}
        {live && (
          <PendingCard
            pending={live}
            onRetry={() => {
              dismiss(sessionId)
              void ask(sessionId, live.question)
            }}
            onDismiss={() => dismiss(sessionId)}
          />
        )}
        {!turns.isLoading && answers.length === 0 && !live && (
          <EmptyState
            title="Ask your first question"
            description="Name a company and what you want to know — for example “Apple's operating margin in fiscal 2024”."
          />
        )}
        <div ref={bottom} />
      </div>

      <div className="no-print sticky bottom-0 bg-gradient-to-t from-bg via-bg to-bg/0 px-4 pt-4 pb-4 sm:px-6">
        <div className="mx-auto max-w-3xl">
          <Composer
            onSubmit={send}
            busy={busy}
            placeholder="Ask a follow-up…"
            attached={docs.data ?? []}
            onAttach={(ids) =>
              attach.mutate(ids, {
                onError: (e) => toast({ tone: 'error', title: "Couldn't attach", description: errorMessage(e) }),
              })
            }
          />
        </div>
      </div>
    </div>
  )
}

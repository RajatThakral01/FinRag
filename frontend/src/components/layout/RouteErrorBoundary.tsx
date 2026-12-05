import { Component, type ReactNode } from 'react'
import { RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'

type State = { error: Error | null }

/**
 * Catches render errors, most often a page bundle that failed to download (offline, or a new
 * deploy replaced it). Shows a way out instead of a blank app (QA E D-07).
 */
export class RouteErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidMount() {
    window.addEventListener('online', this.retry)
  }

  componentWillUnmount() {
    window.removeEventListener('online', this.retry)
  }

  retry = () => {
    if (this.state.error) window.location.reload()
  }

  render() {
    if (!this.state.error) return this.props.children
    const offline = !navigator.onLine
    return (
      <div role="alert" className="flex min-h-[60vh] flex-col items-center justify-center gap-3 px-6 text-center">
        <h1 className="text-lg font-semibold">{offline ? 'You’re offline' : 'This page couldn’t load'}</h1>
        <p className="max-w-sm text-sm text-fg-muted">
          {offline
            ? 'The page will reload when the connection is back.'
            : 'The connection dropped or the app was updated. Reloading usually fixes it.'}
        </p>
        <Button onClick={() => window.location.reload()}>
          <RefreshCw /> Reload
        </Button>
      </div>
    )
  }
}

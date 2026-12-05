import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { TooltipProvider } from './components/ui/overlay'
import { ToastProvider } from './components/ui/toast'
import { AskProvider } from './hooks/ask'
import { ApiError } from './lib/api'
import './index.css'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      refetchOnWindowFocus: false,
      // retry only transient failures (network, bad gateway, timeouts) — not 4xx or "not configured" 503s
      retry: (count, error) =>
        count < 2 &&
        (!(error instanceof ApiError) || error.status === 0 || error.status === 502 || error.status === 504),
    },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <TooltipProvider>
          <ToastProvider>
            <AskProvider>
              <App />
            </AskProvider>
          </ToastProvider>
        </TooltipProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)

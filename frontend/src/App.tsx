import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import { AppShell } from '@/components/layout/AppShell'
import { RouteErrorBoundary } from '@/components/layout/RouteErrorBoundary'
import { Spinner } from '@/components/ui/primitives'

const Landing = lazy(() => import('@/pages/Landing'))
const NewThread = lazy(() => import('@/pages/NewThread'))
const Thread = lazy(() => import('@/pages/Thread'))
const Companies = lazy(() => import('@/pages/Companies'))
const Company = lazy(() => import('@/pages/Company'))
const Compare = lazy(() => import('@/pages/Compare'))
const Library = lazy(() => import('@/pages/Library'))
const Settings = lazy(() => import('@/pages/Settings'))
const Admin = lazy(() => import('@/pages/Admin'))
const Shared = lazy(() => import('@/pages/Shared'))
const Privacy = lazy(() => import('@/pages/Privacy'))
const Terms = lazy(() => import('@/pages/Terms'))
const NotFound = lazy(() => import('@/pages/NotFound'))

function Loading() {
  return (
    <div className="flex h-full min-h-[50vh] items-center justify-center">
      <Spinner className="size-5" />
    </div>
  )
}

export default function App() {
  return (
    <RouteErrorBoundary>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/shared/:token" element={<Shared />} />
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/terms" element={<Terms />} />
          <Route path="/app" element={<AppShell />}>
            <Route
              index
              element={
                <Suspense fallback={<Loading />}>
                  <NewThread />
                </Suspense>
              }
            />
            <Route
              path="s/:sessionId"
              element={
                <Suspense fallback={<Loading />}>
                  <Thread />
                </Suspense>
              }
            />
            <Route
              path="companies"
              element={
                <Suspense fallback={<Loading />}>
                  <Companies />
                </Suspense>
              }
            />
            <Route
              path="c/:ticker"
              element={
                <Suspense fallback={<Loading />}>
                  <Company />
                </Suspense>
              }
            />
            <Route
              path="compare"
              element={
                <Suspense fallback={<Loading />}>
                  <Compare />
                </Suspense>
              }
            />
            <Route
              path="library"
              element={
                <Suspense fallback={<Loading />}>
                  <Library />
                </Suspense>
              }
            />
            <Route
              path="settings"
              element={
                <Suspense fallback={<Loading />}>
                  <Settings />
                </Suspense>
              }
            />
            <Route
              path="admin"
              element={
                <Suspense fallback={<Loading />}>
                  <Admin />
                </Suspense>
              }
            />
          </Route>
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </RouteErrorBoundary>
  )
}

import type { QueryClient } from '@tanstack/react-query'
import { ReactQueryDevtools } from '@tanstack/react-query-devtools'
import { createRootRouteWithContext, Link, Outlet } from '@tanstack/react-router'
import { TanStackRouterDevtools } from '@tanstack/react-router-devtools'

interface RouterContext {
  queryClient: QueryClient
}

export const Route = createRootRouteWithContext<RouterContext>()({
  component: RootLayout,
  notFoundComponent: () => <p className="text-ink-2">Page not found.</p>,
})

const navLink = 'rounded-md px-3 py-1.5 text-sm text-ink-2 hover:bg-line hover:text-ink'

function RootLayout() {
  return (
    <>
      <header className="border-b border-line bg-surface">
        <nav className="mx-auto flex max-w-6xl items-center gap-2 px-6 py-3">
          <Link to="/" className="mr-4 font-semibold tracking-tight">
            ASAM Data Analysis
          </Link>
          <Link to="/" className={navLink} activeProps={{ className: 'text-ink font-medium' }}
            activeOptions={{ exact: true }}>
            Recordings
          </Link>
          <Link to="/recordings/new" className={navLink}
            activeProps={{ className: 'text-ink font-medium' }}>
            Upload
          </Link>
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-6 py-8">
        <Outlet />
      </main>
      {import.meta.env.DEV && (
        <>
          <TanStackRouterDevtools position="bottom-right" />
          <ReactQueryDevtools buttonPosition="bottom-left" />
        </>
      )}
    </>
  )
}

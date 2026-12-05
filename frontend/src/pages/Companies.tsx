import { Building2, Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Card, EmptyState, ErrorState, PageHeader, Skeleton } from '@/components/ui/primitives'
import { useCompanies } from '@/hooks/queries'
import { errorMessage } from '@/lib/api'

export default function Companies() {
  const companies = useCompanies()
  return (
    <div>
      <PageHeader
        title="Companies"
        description="Every 10-K indexed for these companies, plus their XBRL financials."
        actions={
          <Button asChild>
            <Link to="/app/library">
              <Plus /> Add company
            </Link>
          </Button>
        }
      />
      <div className="p-6 md:p-8">
        {companies.isLoading ? (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-28" />
            ))}
          </div>
        ) : companies.isError ? (
          <ErrorState message={errorMessage(companies.error)} onRetry={() => companies.refetch()} />
        ) : !companies.data?.length ? (
          <EmptyState
            icon={<Building2 />}
            title="No companies yet"
            description="Add any SEC-registered company by ticker; its annual reports and financials are indexed in the background."
            action={
              <Button asChild>
                <Link to="/app/library">Add a company</Link>
              </Button>
            }
          />
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {companies.data.map((c) => (
              <li key={c.ticker}>
                <Link to={`/app/c/${c.ticker}`} className="block h-full">
                  <Card className="h-full p-4 transition-colors hover:border-accent/40">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate font-semibold">{c.name}</p>
                        <p className="mt-0.5 truncate text-[13px] text-fg-subtle">{c.sector || 'SEC registrant'}</p>
                      </div>
                      <span className="rounded-md bg-accent-soft px-2 py-1 font-mono text-xs font-semibold text-accent">
                        {c.ticker}
                      </span>
                    </div>
                    <div className="mt-4 flex gap-5 text-[13px] text-fg-muted tabular">
                      <span>
                        <b className="font-medium text-fg">{c.filing_years.length}</b> 10-Ks
                        {c.filing_years.length > 0 && ` · FY${c.filing_years[0]}–${c.filing_years.at(-1)}`}
                      </span>
                      {c.figures_years.length > 0 && (
                        <span>
                          Financials FY{c.figures_years[0]}–{c.figures_years.at(-1)}
                        </span>
                      )}
                    </div>
                  </Card>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

/**
 * Who runs this deployment. Set at build time (frontend/.env.production.local or CI variables);
 * the legal pages and the footer read from here.
 */
const env = import.meta.env

export const SITE = {
  /** Company or person operating this FinRAG deployment (the data controller). */
  operator: env.VITE_OPERATOR_NAME || 'the operator of this site',
  operatorUrl: env.VITE_OPERATOR_URL || '',
  contactEmail: env.VITE_CONTACT_EMAIL || '',
  /** Law governing the terms, e.g. "England and Wales" or "the State of Delaware". */
  jurisdiction: env.VITE_JURISDICTION || '',
  /** Public URL, for canonical links (no trailing slash). */
  url: env.VITE_SITE_URL || '',
  /** "Built by" credit in the footer. */
  builtBy: env.VITE_BUILT_BY_NAME || '',
  builtByUrl: env.VITE_BUILT_BY_URL || '',
  sourceUrl: env.VITE_SOURCE_URL || '',
  updated: '4 December 2026',
} as const

export const contactLine = SITE.contactEmail
  ? `email ${SITE.contactEmail}`
  : 'use the contact details on the operator’s website'

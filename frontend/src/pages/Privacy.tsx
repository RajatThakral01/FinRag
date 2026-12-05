import { Link } from 'react-router-dom'
import { LegalLayout, LegalSection } from '@/components/landing/LegalLayout'
import { contactLine, SITE } from '@/content/site'

// Describes what this codebase actually stores and sends. Have it reviewed for your jurisdiction
// before launch, and update it if you add analytics or other processors.
export default function Privacy() {
  return (
    <LegalLayout title="Privacy">
      <p>
        This page explains what FinRAG stores when you use it, why, who else sees it, and how to delete it. FinRAG is
        operated by {SITE.operator}
        {SITE.operatorUrl && (
          <>
            {' '}
            (<a href={SITE.operatorUrl}>{SITE.operatorUrl.replace(/^https?:\/\//, '')}</a>)
          </>
        )}
        .
      </p>

      <LegalSection title="What we store">
        <ul className="list-disc space-y-2 pl-5">
          <li>
            <b className="text-fg">A visitor cookie</b> (<code>finrag_sid</code>, signed, httpOnly, one year). It is a
            random identifier that keeps your threads together without an account. No advertising or analytics cookies
            are used.
          </li>
          <li>
            <b className="text-fg">Your questions and the answers</b>, with the sources, verification results and usage
            (tokens, cost, timing) for each answer, so your threads reload exactly as answered and daily limits can be
            applied.
          </li>
          <li>
            <b className="text-fg">Documents you upload</b>. The file is kept until it has been indexed, then deleted;
            the extracted text passages are kept so you can ask about them. Only you can search or open them.
          </li>
          <li>
            <b className="text-fg">If you create an account</b>: your email address and a salted, one-way hash of your
            password (scrypt). We never see or store the password itself.
          </li>
          <li>
            <b className="text-fg">Technical logs</b>: request path, status, timing and an anonymous request ID, kept
            for troubleshooting. Your IP address is used in memory to limit abuse and may appear in server access logs.
          </li>
          <li>Your theme preference is saved in your own browser (local storage), not on our servers.</li>
        </ul>
      </LegalSection>

      <LegalSection title="Who processes it">
        <p>
          To answer a question, the question, the relevant passages (from public filings and from documents you attached
          to the thread) and recent turns of the thread are sent to <b className="text-fg">Anthropic</b>, which provides
          the Claude model, under its commercial terms. Anthropic does not train models on this data by default.
        </p>
        <p>
          The service runs on {SITE.operator}’s hosting provider and database. If error reporting is enabled, technical
          details of errors (never passwords) are sent to an error-tracking service. Fonts and all other assets are
          served from this site; no third-party trackers are loaded.
        </p>
        <p>Company filings and financial data are downloaded from the SEC’s public EDGAR system.</p>
      </LegalSection>

      <LegalSection title="Sharing">
        <p>
          Threads are private. If you create a share link, anyone with the link can read that thread’s questions and
          answers (never who asked them) until you revoke it. Featured threads on the home page are chosen by
          administrators from their own threads.
        </p>
      </LegalSection>

      <LegalSection title="How long we keep it, and deleting it">
        <p>
          Your threads, documents and account stay until you delete them. You can delete everything at once in{' '}
          <Link to="/app/settings">Settings → Delete my data</Link>, with or without an account: your threads, answers,
          uploaded documents, API keys and the account itself are removed immediately. Database backups are kept for a
          limited period (seven days by default) and then expire.
        </p>
        <p>
          To ask what we hold about you, correct it, or delete it another way, {contactLine}. Depending on where you
          live you may also have the right to complain to a data-protection authority.
        </p>
      </LegalSection>
    </LegalLayout>
  )
}

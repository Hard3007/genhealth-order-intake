import type { Issue, OrderField } from './api'

export const FIELD_LABELS: Record<OrderField, string> = {
  patient_first_name: 'Patient first name',
  patient_last_name: 'Patient last name',
  patient_dob: 'Date of birth',
  provider_name: 'Ordering provider',
  provider_npi: 'Provider NPI',
}

const label = (field: string): string => FIELD_LABELS[field as OrderField] ?? field

/** Plain-English text for an issue. Falls back to the server's message. */
export function issueText(issue: Issue): string {
  const name = label(issue.field)
  switch (issue.code) {
    case 'missing':
      return `${name} is missing.`
    case 'checksum_failed':
      return 'NPI failed checksum, please verify.'
    case 'age_over_120':
      return 'Patient would be over 120 years old, please verify the date of birth.'
    case 'invalid_date':
      return 'Date of birth is not a real calendar date.'
    case 'dob_in_future':
      return 'Date of birth is in the future.'
    case 'not_found_in_text':
      return `${name} could not be found in the document text, please enter it from the document.`
    case 'malformed':
      if (issue.field === 'provider_npi') return 'NPI must be exactly 10 digits.'
      if (issue.field === 'patient_dob') return 'Date of birth is not in a recognized format.'
      return `${name} contains characters that are not allowed.`
    default:
      return issue.message
  }
}

/** "1900-12-05" -> "12/05/1900" without timezone conversion. */
export function formatDob(iso: string | null): string {
  if (!iso) return '-'
  const [y, m, d] = iso.split('-')
  return `${m}/${d}/${y}`
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function patientName(first: string | null, last: string | null): string {
  return [first, last].filter(Boolean).join(' ') || '-'
}

import { useEffect, useState, type FormEvent } from 'react'
import { ApiError, deleteOrder, getOrder, ORDER_FIELDS, updateOrder, type Issue, type Order, type OrderField, type OrderValues } from '../api'
import { FIELD_LABELS, formatDateTime, issueText, patientName } from '../format'
import { Alert, Button, Card, Spinner, StatusBadge } from './ui'

type FormState = Record<OrderField, string>

const toForm = (o: Order): FormState =>
  Object.fromEntries(ORDER_FIELDS.map((f) => [f, o[f] ?? ''])) as FormState

function IssueRow({ issue, onConfirm, confirmDisabled }: { issue: Issue; onConfirm?: () => void; confirmDisabled?: boolean }) {
  const isError = issue.level === 'error'
  return (
    <div
      className={`mt-1.5 flex items-start justify-between gap-3 rounded-md px-2.5 py-1.5 text-xs ${
        isError ? 'bg-red-50 text-red-800' : 'bg-amber-50 text-amber-900'
      }`}
    >
      <span>
        <span className="font-semibold">{isError ? 'Error: ' : 'Warning: '}</span>
        {issueText(issue)}
      </span>
      {!isError && onConfirm && (
        <Button
          type="button"
          variant="secondary"
          onClick={onConfirm}
          disabled={confirmDisabled}
          title={confirmDisabled ? 'Save or undo your edit to this field first' : 'Accept this value as correct'}
          className="shrink-0 px-2 py-0.5 text-xs"
        >
          Confirm
        </Button>
      )}
    </div>
  )
}

export function OrderDetailPage({ id, onBack }: { id: number; onBack: () => void }) {
  const [order, setOrder] = useState<Order | null>(null)
  const [form, setForm] = useState<FormState | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saveIssues, setSaveIssues] = useState<Issue[]>([])
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState(false)
  const [confirmingDelete, setConfirmingDelete] = useState(false)

  useEffect(() => {
    getOrder(id)
      .then((o) => {
        setOrder(o)
        setForm(toForm(o))
      })
      .catch((err) => setLoadError(err instanceof ApiError && err.status === 404 ? 'Order not found.' : String(err.message ?? err)))
  }, [id])

  if (loadError) {
    return (
      <div className="space-y-4">
        <Button variant="ghost" onClick={onBack}>&larr; All orders</Button>
        <Alert>{loadError}</Alert>
      </div>
    )
  }
  if (!order || !form) {
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Spinner /> Loading order...
      </div>
    )
  }

  const dirty = ORDER_FIELDS.filter((f) => form[f] !== (order[f] ?? ''))

  function applyResult(o: Order) {
    setOrder(o)
    setForm(toForm(o))
    setSaveIssues([])
    setError(null)
  }

  async function run(update: Parameters<typeof updateOrder>[1]) {
    setBusy(true)
    setError(null)
    setSaved(false)
    try {
      applyResult(await updateOrder(id, update))
      setSaved(true)
    } catch (err) {
      if (err instanceof ApiError && err.issues.length) {
        setSaveIssues(err.issues)
        setError('Some values are invalid. Fix the highlighted fields and save again.')
      } else {
        setError(err instanceof ApiError ? err.message : 'Save failed')
      }
    } finally {
      setBusy(false)
    }
  }

  function save(e: FormEvent) {
    e.preventDefault()
    if (!form) return
    const values: OrderValues = {}
    for (const f of dirty) values[f] = form[f].trim() === '' ? null : form[f].trim()
    void run(values)
  }

  async function remove() {
    setBusy(true)
    try {
      await deleteOrder(id)
      onBack()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Delete failed')
      setBusy(false)
      setConfirmingDelete(false)
    }
  }

  const inputBase = 'mt-1 block w-full rounded-md border-0 px-3 py-2 text-sm ring-1 focus:ring-2 focus:outline-none'

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <Button variant="ghost" onClick={onBack}>&larr; All orders</Button>
        <span className="text-xs text-slate-500">
          Created {formatDateTime(order.created_at)} &middot; Updated {formatDateTime(order.updated_at)}
        </span>
      </div>

      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-lg font-semibold">
              {patientName(order.patient_first_name, order.patient_last_name)}
              <span className="ml-2 text-sm font-normal text-slate-400">#{order.id}</span>
            </h1>
            {order.source_filename && (
              <p className="mt-0.5 text-xs text-slate-500">
                From {order.source_filename}
                {order.page_count ? ` (${order.page_count} page${order.page_count === 1 ? '' : 's'})` : ''}
              </p>
            )}
          </div>
          <StatusBadge status={order.status} />
        </div>

        {order.extraction_notes && (
          <div className="mt-4 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600 ring-1 ring-slate-200">
            <span className="font-semibold text-slate-700">Extractor notes: </span>
            {order.extraction_notes}
          </div>
        )}

        <form onSubmit={save} className="mt-5 space-y-4">
          {error && <Alert>{error}</Alert>}
          {saved && !error && dirty.length === 0 && <Alert kind="info">Saved.</Alert>}

          <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
            {ORDER_FIELDS.map((f) => {
              const rejected = saveIssues.filter((i) => i.field === f)
              const issues = rejected.length ? rejected : order.issues.filter((i) => i.field === f)
              const confirmed = order.confirmed_warnings.filter((c) => c.field === f)
              const hasError = issues.some((i) => i.level === 'error')
              const hasWarning = issues.some((i) => i.level === 'warning')
              const ring = hasError ? 'ring-red-400 focus:ring-red-500' : hasWarning ? 'ring-amber-400 focus:ring-amber-500' : 'ring-slate-300 focus:ring-slate-900'
              return (
                <div key={f} className={f === 'provider_name' ? 'sm:col-start-1' : ''}>
                  <label className="block text-sm font-medium text-slate-700">
                    {FIELD_LABELS[f]}
                    <input
                      className={`${inputBase} ${ring} ${f === 'provider_npi' ? 'font-mono' : ''}`}
                      type={f === 'patient_dob' ? 'date' : 'text'}
                      inputMode={f === 'provider_npi' ? 'numeric' : undefined}
                      value={form[f]}
                      onChange={(e) => {
                        setForm({ ...form, [f]: e.target.value })
                        setSaved(false)
                        if (rejected.length) setSaveIssues(saveIssues.filter((i) => i.field !== f))
                      }}
                    />
                  </label>
                  {issues.map((issue) => (
                    <IssueRow
                      key={`${issue.field}-${issue.code}`}
                      issue={issue}
                      onConfirm={rejected.length ? undefined : () => void run({ confirm_warnings: [f] })}
                      confirmDisabled={busy || dirty.includes(f)}
                    />
                  ))}
                  {confirmed.map((c) => (
                    <p key={`${c.field}-${c.code}`} className="mt-1.5 text-xs text-slate-500">
                      &#10003; Confirmed: {issueText(c)} <span className="text-slate-400">({formatDateTime(c.confirmed_at)})</span>
                    </p>
                  ))}
                </div>
              )
            })}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
            <div className="flex items-center gap-2">
              <Button type="submit" disabled={busy || dirty.length === 0}>
                {busy && <Spinner />}
                Save changes
              </Button>
              {dirty.length > 0 && (
                <Button type="button" variant="ghost" onClick={() => { setForm(toForm(order)); setSaveIssues([]); setError(null) }}>
                  Discard
                </Button>
              )}
            </div>

            {confirmingDelete ? (
              <div className="flex items-center gap-2 text-sm">
                <span className="text-slate-600">Delete this order permanently?</span>
                <Button type="button" variant="secondary" onClick={() => setConfirmingDelete(false)} disabled={busy}>
                  Cancel
                </Button>
                <Button type="button" variant="danger" onClick={() => void remove()} disabled={busy}>
                  Delete
                </Button>
              </div>
            ) : (
              <Button type="button" variant="ghost" className="text-red-600 hover:bg-red-50 hover:text-red-700" onClick={() => setConfirmingDelete(true)}>
                Delete order
              </Button>
            )}
          </div>
        </form>
      </Card>
    </div>
  )
}

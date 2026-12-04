import { useEffect, useRef, useState, type DragEvent } from 'react'
import { ApiError, listOrders, uploadOrder, type Order } from '../api'
import { formatDateTime, formatDob, patientName } from '../format'
import { Alert, Card, Spinner, StatusBadge } from './ui'

function UploadZone({ onUploaded }: { onUploaded: (order: Order) => void }) {
  const [dragging, setDragging] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  async function handleFile(file: File | undefined) {
    if (!file || busy) return
    setError(null)
    if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) {
      setError('Please choose a PDF file.')
      return
    }
    setBusy(true)
    try {
      onUploaded(await uploadOrder(file))
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Upload failed')
    } finally {
      setBusy(false)
      if (inputRef.current) inputRef.current.value = ''
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    void handleFile(e.dataTransfer.files[0])
  }

  return (
    <div className="space-y-2">
      <div
        role="button"
        tabIndex={0}
        aria-busy={busy}
        onClick={() => !busy && inputRef.current?.click()}
        onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && !busy && inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-8 text-center transition ${
          dragging ? 'border-slate-900 bg-slate-100' : 'border-slate-300 bg-white hover:border-slate-400'
        } ${busy ? 'cursor-wait' : ''}`}
      >
        {busy ? (
          <div className="flex items-center gap-3 text-sm font-medium text-slate-700">
            <Spinner className="size-5" />
            Reading document...
          </div>
        ) : (
          <>
            <p className="text-sm font-medium text-slate-800">Drop a faxed order PDF here, or click to choose</p>
            <p className="mt-1 text-xs text-slate-500">Scanned or digital, up to 20 MB and 50 pages</p>
          </>
        )}
        <input ref={inputRef} type="file" accept="application/pdf,.pdf" className="hidden" onChange={(e) => void handleFile(e.target.files?.[0])} />
      </div>
      {error && <Alert>{error}</Alert>}
    </div>
  )
}

export function OrdersPage({ onOpen }: { onOpen: (id: number) => void }) {
  const [orders, setOrders] = useState<Order[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    listOrders()
      .then(setOrders)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Could not load orders'))
  }, [])

  return (
    <div className="space-y-6">
      <UploadZone onUploaded={(order) => onOpen(order.id)} />

      <Card className="overflow-hidden">
        <div className="border-b border-slate-200 px-4 py-3">
          <h2 className="text-sm font-semibold">Orders</h2>
        </div>
        {error && (
          <div className="p-4">
            <Alert>{error}</Alert>
          </div>
        )}
        {!orders && !error && (
          <div className="flex items-center gap-2 p-4 text-sm text-slate-500">
            <Spinner /> Loading...
          </div>
        )}
        {orders && orders.length === 0 && <p className="p-6 text-center text-sm text-slate-500">No orders yet. Upload a PDF to start.</p>}
        {orders && orders.length > 0 && (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-medium tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-2.5">Patient</th>
                  <th className="px-4 py-2.5">DOB</th>
                  <th className="px-4 py-2.5">Provider</th>
                  <th className="px-4 py-2.5">NPI</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {orders.map((o) => (
                  <tr key={o.id} onClick={() => onOpen(o.id)} className="cursor-pointer hover:bg-slate-50">
                    <td className="px-4 py-2.5 font-medium">
                      <a href={`#/orders/${o.id}`} onClick={(e) => e.stopPropagation()} className="hover:underline">
                        {patientName(o.patient_first_name, o.patient_last_name)}
                      </a>
                    </td>
                    <td className="px-4 py-2.5 tabular-nums">{formatDob(o.patient_dob)}</td>
                    <td className="px-4 py-2.5">{o.provider_name ?? '-'}</td>
                    <td className="px-4 py-2.5 font-mono text-xs">{o.provider_npi ?? '-'}</td>
                    <td className="px-4 py-2.5">
                      <StatusBadge status={o.status} />
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap text-slate-500">{formatDateTime(o.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}

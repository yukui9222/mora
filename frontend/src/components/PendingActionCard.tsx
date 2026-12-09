import {
  AlertTriangle,
  ArrowRight,
  Building2,
  Car,
  Check,
  Compass,
  Loader2,
  Plane,
  ShieldCheck,
} from 'lucide-react';
import type { AirportMeta, PendingAction, PendingActionItem } from '../types';

interface PendingActionCardProps {
  pendingAction: PendingAction;
  submitting: 'approve' | 'reject' | null;
  onDecision: (decision: 'approve' | 'reject') => void;
}

function formatMonthDay(isoDate: string): string {
  if (!isoDate) return '--';
  const match = isoDate.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return isoDate;
  return `${Number(match[2])}月${Number(match[3])}日`;
}

function splitDateTime(raw: string): { date: string; time: string } {
  if (!raw) return { date: '--', time: '--:--' };
  const cleaned = raw.replace('T', ' ').trim();
  const [datePart = '--', timePart = ''] = cleaned.split(' ');
  return { date: datePart, time: timePart.slice(0, 5) || '--:--' };
}

function ItemIcon({ item }: { item: PendingActionItem }) {
  if (item.tone === 'danger') {
    return (
      <span className="w-10 h-10 rounded-xl bg-[#FFF1F2] text-[#BE123C] shrink-0 flex items-center justify-center">
        <AlertTriangle className="w-5 h-5" />
      </span>
    );
  }
  switch (item.kind) {
    case 'hotel':
      return (
        <span className="w-10 h-10 rounded-xl bg-[#FEF3C7] text-[#B45309] shrink-0 flex items-center justify-center">
          <Building2 className="w-5 h-5" />
        </span>
      );
    case 'flight':
      return (
        <span className="w-10 h-10 rounded-xl bg-[#EFF6FF] text-[#2563EB] shrink-0 flex items-center justify-center">
          <Plane className="w-5 h-5" />
        </span>
      );
    case 'car':
      return (
        <span className="w-10 h-10 rounded-xl bg-[#E0F2FE] text-[#0369A1] shrink-0 flex items-center justify-center">
          <Car className="w-5 h-5" />
        </span>
      );
    case 'excursion':
      return (
        <span className="w-10 h-10 rounded-xl bg-[#ECFDF5] text-[#047857] shrink-0 flex items-center justify-center">
          <Compass className="w-5 h-5" />
        </span>
      );
    default:
      return (
        <span className="w-10 h-10 rounded-xl bg-[#EFF6FF] text-[#2563EB] shrink-0 flex items-center justify-center">
          <ShieldCheck className="w-5 h-5" />
        </span>
      );
  }
}

function HotelStructuredBody({ summary }: { summary: Record<string, unknown> }) {
  const name = String(summary.name || '');
  const location = String(summary.location || '');
  const tier = String(summary.price_tier_label || '');
  const checkin = String(summary.checkin_date || '');
  const checkout = String(summary.checkout_date || '');
  const nights = typeof summary.nights === 'number' ? summary.nights : null;
  const roomCount = Number(summary.room_count || 1);
  const bookingId = summary.booking_id ? String(summary.booking_id) : '';

  return (
    <div className="rounded-xl bg-[#F8FAFC] px-4 py-4 space-y-4">
      <div>
        <div className="text-[18px] font-semibold tracking-[-0.02em] text-[#0F172A]">
          {name}
        </div>
        <div className="mt-0.5 text-[13px] text-[#475569] tabular">
          {[location, tier, bookingId ? `订单 #${bookingId}` : '']
            .filter(Boolean)
            .join(' · ')}
        </div>
      </div>

      {checkin && checkout && (
        <div className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-3 pt-3 border-t border-[#E6ECF4]">
          <div>
            <div className="text-[13px] text-[#475569]">入住</div>
            <div className="mt-0.5 text-[18px] font-semibold text-[#0F172A] tabular">
              {formatMonthDay(checkin)}
            </div>
            <div className="text-[13px] text-[#475569] tabular">{checkin}</div>
          </div>

          <div className="flex flex-col items-center px-2">
            {nights !== null && (
              <span className="text-[13px] font-medium text-[#2563EB] tabular mb-1">
                共 {nights} 晚
              </span>
            )}
            <div className="w-16 sm:w-24 flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-[#CBD5E1]" />
              <span className="flex-1 border-t border-dashed border-[#CBD5E1]" />
              <ArrowRight className="w-3.5 h-3.5 text-[#2563EB] shrink-0" />
            </div>
          </div>

          <div className="text-right">
            <div className="text-[13px] text-[#475569]">退房</div>
            <div className="mt-0.5 text-[18px] font-semibold text-[#0F172A] tabular">
              {formatMonthDay(checkout)}
            </div>
            <div className="text-[13px] text-[#475569] tabular">{checkout}</div>
          </div>
        </div>
      )}

      <div className="pt-2.5 border-t border-[#E6ECF4] flex flex-wrap items-center justify-between gap-2 text-[13px] text-[#475569] tabular">
        <span>预订房量：{roomCount} 间客房</span>
        <span>实时库存锁定</span>
      </div>
    </div>
  );
}

function FlightStructuredBody({ summary }: { summary: Record<string, unknown> }) {
  const flightNo = String(summary.flight_no || '');
  const ticketNo = String(summary.ticket_no || '');
  const fareLabel = String(summary.fare_label || '');
  const aircraftCode = String(summary.aircraft_code || '');
  const departure = summary.departure as AirportMeta | undefined;
  const arrival = summary.arrival as AirportMeta | undefined;
  const dep = splitDateTime(String(summary.scheduled_departure || ''));
  const arr = splitDateTime(String(summary.scheduled_arrival || ''));
  const duration = String(summary.duration_label || '');

  return (
    <div className="rounded-xl bg-[#F8FAFC] px-4 py-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-[#475569] tabular">
        <span className="font-semibold text-[#0F172A]">
          {[
            `航班 ${flightNo}`,
            dep.date,
            fareLabel,
            aircraftCode,
          ]
            .filter(Boolean)
            .join(' · ')}
        </span>
        {ticketNo && <span>票号 {ticketNo}</span>}
      </div>

      {departure && arrival && (
        <div className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-3">
          <div>
            <div className="text-[22px] font-semibold tracking-[-0.02em] text-[#0F172A] tabular">
              {dep.time}
            </div>
            <div className="mt-0.5 text-[15px] font-medium text-[#0F172A]">
              {departure.city}{' '}
              <span className="text-[#475569] tabular">{departure.code}</span>
            </div>
            <div className="text-[13px] text-[#64748B] truncate">
              {departure.airport}
            </div>
          </div>

          <div className="flex flex-col items-center px-2">
            <span className="text-[13px] font-medium text-[#2563EB] tabular mb-1">
              {duration || '直飞'}
            </span>
            <div className="w-16 sm:w-24 flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-[#93C5FD]" />
              <span className="flex-1 border-t border-dashed border-[#93C5FD]" />
              <ArrowRight className="w-3.5 h-3.5 text-[#2563EB] shrink-0" />
            </div>
          </div>

          <div className="text-right">
            <div className="text-[22px] font-semibold tracking-[-0.02em] text-[#0F172A] tabular">
              {arr.time}
            </div>
            <div className="mt-0.5 text-[15px] font-medium text-[#0F172A]">
              {arrival.city}{' '}
              <span className="text-[#475569] tabular">{arrival.code}</span>
            </div>
            <div className="text-[13px] text-[#64748B] truncate">
              {arrival.airport}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function GenericFieldsBody({ item }: { item: PendingActionItem }) {
  const summary = item.summary;
  if (summary && typeof summary.name === 'string') {
    const location = String(summary.location || '');
    const tier = String(summary.price_tier_label || '');
    const startDate = String(summary.start_date || '');
    const endDate = String(summary.end_date || '');
    const details = String(summary.details || '');

    return (
      <div className="rounded-xl bg-[#F8FAFC] px-4 py-3.5 space-y-1.5">
        <div className="text-[18px] font-semibold text-[#0F172A]">
          {summary.name}
        </div>
        <div className="text-[13px] text-[#475569] tabular">
          {[location, tier, startDate && endDate ? `${startDate} 至 ${endDate}` : '']
            .filter(Boolean)
            .join(' · ')}
        </div>
        {details && (
          <p className="text-[15px] text-[#475569] pt-1">{details}</p>
        )}
      </div>
    );
  }

  return (
    <dl className="rounded-xl bg-[#F8FAFC] px-4 py-3.5 grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2.5">
      {item.fields.map((field) => (
        <div key={`${item.id}-${field.label}`} className="min-w-0">
          <dt className="text-[13px] text-[#475569]">{field.label}</dt>
          <dd className="mt-0.5 text-[15px] font-medium text-[#0F172A] tabular break-words">
            {field.value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function PendingActionCard({
  pendingAction,
  submitting,
  onDecision,
}: PendingActionCardProps) {
  const items = pendingAction.items || [];
  if (items.length === 0) return null;

  const first = items[0];
  const hasDanger = items.some((item) => item.tone === 'danger');
  const confirmLabel =
    items.length === 1
      ? first.confirm_label || (hasDanger ? '确认取消' : '确认预订')
      : hasDanger
        ? '确认全部取消'
        : '确认全部预订';
  const cancelLabel =
    items.length === 1 ? first.cancel_label || '取消' : '暂不执行';

  return (
    <section
      aria-label="订单确认"
      className="animate-fade-up surface-card rounded-2xl overflow-hidden max-w-[600px]"
    >
      {/* Top 3px refined brand stripe */}
      <div
        className="h-[3px] w-full"
        style={{ backgroundColor: hasDanger ? '#E11D48' : '#2563EB' }}
      />

      <div className="p-5 sm:p-6 space-y-4">
        <div className="flex items-start gap-3.5">
          <ItemIcon item={first} />
          <div className="min-w-0">
            <h3 className="text-[18px] font-semibold tracking-[-0.02em] text-[#0F172A]">
              {items.length === 1 ? first.title : '请核对以下行程变更'}
            </h3>
            <p className="mt-0.5 text-[13px] text-[#475569]">
              {items.length === 1
                ? first.subtitle
                : '确认后系统将依次为您完成以下订单操作'}
            </p>
          </div>
        </div>

        <div className="space-y-3">
          {items.map((item, idx) => (
            <div key={item.id || idx}>
              {items.length > 1 && (
                <div className="text-[13px] font-semibold text-[#0F172A] mb-2">
                  {item.title}
                </div>
              )}
              {item.kind === 'hotel' && item.summary ? (
                <HotelStructuredBody summary={item.summary} />
              ) : item.kind === 'flight' && item.summary ? (
                <FlightStructuredBody summary={item.summary} />
              ) : (
                <GenericFieldsBody item={item} />
              )}
            </div>
          ))}
        </div>

        <div className="pt-2 flex flex-wrap items-center justify-end gap-2.5">
          <button
            type="button"
            disabled={submitting !== null}
            onClick={() => onDecision('reject')}
            className="interactive-surface h-10 px-4 rounded-xl border border-[#CBD5E1] bg-white hover:bg-[#F8FAFC] text-[#0F172A] text-[15px] font-medium disabled:opacity-60 cursor-pointer disabled:cursor-not-allowed"
          >
            {submitting === 'reject' ? '正在取消…' : cancelLabel}
          </button>

          <button
            type="button"
            disabled={submitting !== null}
            onClick={() => onDecision('approve')}
            className={`interactive-surface h-10 px-5 rounded-xl text-white text-[15px] font-medium flex items-center gap-2 disabled:opacity-60 cursor-pointer disabled:cursor-not-allowed ${
              hasDanger
                ? 'bg-[#BE123C] hover:bg-[#9F1239]'
                : 'bg-[#2563EB] hover:bg-[#1D4ED8]'
            }`}
          >
            {submitting === 'approve' ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>正在处理…</span>
              </>
            ) : (
              <>
                <Check className="w-4 h-4" />
                <span>{confirmLabel}</span>
              </>
            )}
          </button>
        </div>
      </div>
    </section>
  );
}

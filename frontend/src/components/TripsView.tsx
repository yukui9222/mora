import { useState } from 'react';
import {
  ArrowRight,
  Building2,
  Car,
  Compass,
  Menu,
  Plane,
  RefreshCw,
} from 'lucide-react';
import type {
  CarTrip,
  ExcursionTrip,
  FlightTrip,
  HotelTrip,
  TripsPayload,
  User,
} from '../types';

type TripFilter = 'all' | 'flights' | 'hotels' | 'cars' | 'excursions';

interface TripsViewProps {
  user: User;
  trips: TripsPayload | null;
  loading: boolean;
  onRefresh: () => void;
  onAskAssistant: (prompt: string) => void;
  onOpenMobileMenu: () => void;
}

function splitDateTime(raw: string): { date: string; time: string } {
  if (!raw) return { date: '--', time: '--:--' };
  const cleaned = raw.replace('T', ' ').trim();
  const parts = cleaned.split(' ');
  const datePart = parts[0] || '--';
  const timePart = (parts[1] || '').slice(0, 5) || '--:--';
  return { date: datePart, time: timePart };
}

function parseMonthDay(isoDate: string): { month: string; day: string } {
  const match = (isoDate || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return { month: '--', day: '--' };
  return { month: `${Number(match[2])}月`, day: `${Number(match[3])}` };
}

function FlightCard({
  flight,
  onAskAssistant,
}: {
  flight: FlightTrip;
  onAskAssistant: (prompt: string) => void;
}) {
  const dep = splitDateTime(flight.scheduled_departure);
  const arr = splitDateTime(flight.scheduled_arrival);

  return (
    <article className="surface-card rounded-2xl overflow-hidden">
      <div className="p-5 sm:p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 text-[15px] font-semibold text-[#0F172A] tabular">
            <span className="w-8 h-8 rounded-lg bg-[#EFF6FF] text-[#2563EB] flex items-center justify-center shrink-0">
              <Plane className="w-4 h-4" />
            </span>
            <span>{flight.flight_no}</span>
            <span className="text-[#CBD5E1] font-normal">/</span>
            <span className="text-[#475569] font-normal">{dep.date}</span>
            <span className="text-[#CBD5E1] font-normal">/</span>
            <span className="text-[#475569] font-normal">{flight.fare_label}</span>
          </div>
          <span className="text-[13px] font-medium text-[#047857]">
            {flight.status_label}
          </span>
        </div>

        {/* Boarding-pass route line */}
        <div className="grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-4 sm:gap-8">
          <div>
            <div className="text-[28px] sm:text-[32px] font-semibold tracking-[-0.03em] leading-none text-[#0F172A] tabular">
              {dep.time}
            </div>
            <div className="mt-2 text-[15px] font-semibold text-[#0F172A]">
              {flight.departure.city}{' '}
              <span className="tabular font-medium text-[#475569]">
                {flight.departure.code}
              </span>
            </div>
            <div className="text-[13px] text-[#64748B] truncate">
              {flight.departure.airport}
            </div>
          </div>

          <div className="flex flex-col items-center justify-center px-2">
            <span className="text-[13px] font-medium text-[#2563EB] tabular mb-1.5">
              {flight.duration_label || '直飞'}
            </span>
            <div className="w-20 sm:w-32 flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-[#93C5FD]" />
              <span className="flex-1 border-t border-dashed border-[#93C5FD]" />
              <ArrowRight className="w-3.5 h-3.5 text-[#2563EB] shrink-0" />
            </div>
          </div>

          <div className="text-right">
            <div className="text-[28px] sm:text-[32px] font-semibold tracking-[-0.03em] leading-none text-[#0F172A] tabular">
              {arr.time}
            </div>
            <div className="mt-2 text-[15px] font-semibold text-[#0F172A]">
              {flight.arrival.city}{' '}
              <span className="tabular font-medium text-[#475569]">
                {flight.arrival.code}
              </span>
            </div>
            <div className="text-[13px] text-[#64748B] truncate">
              {flight.arrival.airport}
            </div>
          </div>
        </div>
      </div>

      {/* Boarding-pass stub bar */}
      <div className="px-5 sm:px-6 py-3.5 bg-[#F8FAFC] border-t border-[#E6ECF4] flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[13px] text-[#475569] tabular">
          <span>座位：{flight.seat_no}</span>
          <span>票号：{flight.ticket_no}</span>
          <span>订座号：{flight.book_ref}</span>
        </div>

        <button
          type="button"
          onClick={() =>
            onAskAssistant(
              `请帮我查看航班 ${flight.flight_no}（票号 ${flight.ticket_no}，${flight.departure.city}飞往${flight.arrival.city}）的改签或退票方案。`,
            )
          }
          className="interactive-surface text-[13px] font-medium text-[#2563EB] hover:text-[#1D4ED8] flex items-center gap-1 cursor-pointer"
        >
          <span>让助手协助改签或退票</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>
    </article>
  );
}

function HotelCard({
  hotel,
  onAskAssistant,
}: {
  hotel: HotelTrip;
  onAskAssistant: (prompt: string) => void;
}) {
  const isCancelled = hotel.status === 'cancelled';
  const cal = parseMonthDay(hotel.checkin_date);

  return (
    <article className="surface-card rounded-2xl overflow-hidden">
      <div className="p-5 sm:p-6 flex flex-col sm:flex-row gap-4 sm:gap-5">
        {/* Architectural date tile */}
        <div
          className={`w-16 h-16 rounded-xl shrink-0 flex flex-col items-center justify-center tabular ${
            isCancelled
              ? 'bg-[#F1F5F9] text-[#64748B]'
              : 'bg-[#FFFBEB] text-[#B45309] border border-[#FDE68A]'
          }`}
        >
          <span className="text-[13px] font-medium leading-none">{cal.month}</span>
          <span className="mt-1 text-[22px] font-semibold leading-none">
            {cal.day}
          </span>
        </div>

        <div className="min-w-0 flex-1 space-y-2.5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <Building2 className="w-4 h-4 text-[#B45309] shrink-0" />
                <h3 className="text-[18px] font-semibold tracking-[-0.01em] text-[#0F172A]">
                  {hotel.name}
                </h3>
              </div>
              <p className="mt-0.5 text-[13px] text-[#475569] tabular">
                {hotel.location} · {hotel.price_tier_label} · 订单 #{hotel.booking_id}
              </p>
            </div>

            <span
              className={`text-[13px] font-medium ${
                isCancelled ? 'text-[#64748B]' : 'text-[#047857]'
              }`}
            >
              {hotel.status_label}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[15px] text-[#0F172A] tabular">
            <span>
              {hotel.checkin_date} 至 {hotel.checkout_date}
            </span>
            <span className="text-[#475569]">
              共 {hotel.nights} 晚 · {hotel.room_count} 间
            </span>
          </div>

          {hotel.description && (
            <p className="text-[15px] text-[#475569] leading-[1.6] max-w-[65ch]">
              {hotel.description}
            </p>
          )}
        </div>
      </div>

      {!isCancelled && (
        <div className="px-5 sm:px-6 py-3 bg-[#F8FAFC] border-t border-[#E6ECF4] flex justify-end">
          <button
            type="button"
            onClick={() =>
              onAskAssistant(
                `我想调整或取消我的酒店预订：${hotel.name}（订单号 ${hotel.booking_id}，入住日期 ${hotel.checkin_date} 至 ${hotel.checkout_date}）。`,
              )
            }
            className="interactive-surface text-[13px] font-medium text-[#2563EB] hover:text-[#1D4ED8] flex items-center gap-1 cursor-pointer"
          >
            <span>修改日期或取消预订</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </article>
  );
}

function CarCard({
  car,
  onAskAssistant,
}: {
  car: CarTrip;
  onAskAssistant: (prompt: string) => void;
}) {
  return (
    <article className="surface-card rounded-2xl p-5 flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-start gap-3.5">
        <span className="w-10 h-10 rounded-xl bg-[#E0F2FE] text-[#0369A1] shrink-0 flex items-center justify-center">
          <Car className="w-5 h-5" />
        </span>
        <div>
          <h3 className="text-[15px] font-semibold text-[#0F172A]">{car.name}</h3>
          <p className="mt-1 text-[13px] text-[#475569] tabular">
            {car.location} · {car.price_tier_label} · 用车周期 {car.start_date} 至{' '}
            {car.end_date}
          </p>
        </div>
      </div>

      <button
        type="button"
        onClick={() =>
          onAskAssistant(
            `请帮我查看或调整我的租车订单：${car.name}（${car.location}）。`,
          )
        }
        className="interactive-surface text-[13px] font-medium text-[#2563EB] hover:text-[#1D4ED8] flex items-center gap-1 cursor-pointer"
      >
        <span>联系助手调整</span>
        <ArrowRight className="w-3.5 h-3.5" />
      </button>
    </article>
  );
}

function ExcursionCard({
  item,
  onAskAssistant,
}: {
  item: ExcursionTrip;
  onAskAssistant: (prompt: string) => void;
}) {
  return (
    <article className="surface-card rounded-2xl p-5 flex flex-col gap-2.5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="w-9 h-9 rounded-xl bg-[#ECFDF5] text-[#047857] shrink-0 flex items-center justify-center mt-0.5">
            <Compass className="w-4 h-4" />
          </span>
          <div>
            <h3 className="text-[15px] font-semibold text-[#0F172A]">
              {item.name}
            </h3>
            <p className="mt-0.5 text-[13px] text-[#475569]">
              {item.location}
              {item.keywords.length > 0 ? ` · ${item.keywords.join(' / ')}` : ''}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() =>
            onAskAssistant(
              `我想调整已加入行程的景点活动：${item.name}（${item.location}）。`,
            )
          }
          className="interactive-surface text-[13px] font-medium text-[#2563EB] hover:text-[#1D4ED8] flex items-center gap-1 cursor-pointer"
        >
          <span>调整或取消行程</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      {item.details && (
        <p className="text-[15px] text-[#475569] leading-[1.6] max-w-[65ch] sm:pl-12">
          {item.details}
        </p>
      )}
    </article>
  );
}

export function TripsView({
  user,
  trips,
  loading,
  onRefresh,
  onAskAssistant,
  onOpenMobileMenu,
}: TripsViewProps) {
  const [filter, setFilter] = useState<TripFilter>('all');

  const summary = trips?.summary || {
    total: 0,
    flights: 0,
    hotels: 0,
    cars: 0,
    excursions: 0,
  };

  const tabs: Array<{ id: TripFilter; label: string; count: number }> = [
    { id: 'all', label: '全部', count: summary.total },
    { id: 'flights', label: '机票', count: summary.flights },
    { id: 'hotels', label: '酒店', count: summary.hotels },
    { id: 'cars', label: '租车', count: summary.cars },
    { id: 'excursions', label: '景点', count: summary.excursions },
  ];

  const showFlights = filter === 'all' || filter === 'flights';
  const showHotels = filter === 'all' || filter === 'hotels';
  const showCars = filter === 'all' || filter === 'cars';
  const showExcursions = filter === 'all' || filter === 'excursions';

  const flights = trips?.flights || [];
  const hotels = trips?.hotels || [];
  const cars = trips?.cars || [];
  const excursions = trips?.excursions || [];

  const isCurrentFilterEmpty =
    (filter === 'all' &&
      flights.length === 0 &&
      hotels.length === 0 &&
      cars.length === 0 &&
      excursions.length === 0) ||
    (filter === 'flights' && flights.length === 0) ||
    (filter === 'hotels' && hotels.length === 0) ||
    (filter === 'cars' && cars.length === 0) ||
    (filter === 'excursions' && excursions.length === 0);

  return (
    <div className="h-full flex flex-col bg-[#F8FAFC]">
      {/* Clean white header */}
      <header className="h-16 px-4 sm:px-8 border-b border-[#E6ECF4] bg-white flex items-center justify-between gap-4 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={onOpenMobileMenu}
            aria-label="打开导航菜单"
            className="lg:hidden p-2 -ml-2 rounded-lg text-[#475569] hover:bg-[#F1F5F9] cursor-pointer"
          >
            <Menu className="w-5 h-5" />
          </button>
          <h1 className="text-[18px] font-semibold tracking-[-0.02em] text-[#0F172A]">
            我的行程
          </h1>
          <span className="hidden sm:inline text-[13px] text-[#64748B] tabular">
            {user.display_name} · 旅客号 {user.passenger_id}
          </span>
        </div>

        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="interactive-surface h-9 px-3 rounded-lg text-[13px] font-medium text-[#475569] hover:text-[#0F172A] hover:bg-[#F1F5F9] flex items-center gap-1.5 cursor-pointer disabled:opacity-60"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>刷新数据</span>
        </button>
      </header>

      {/* Scrollable glacier-canvas dashboard */}
      <div className="flex-1 overflow-y-auto px-4 sm:px-8 py-6">
        <div className="w-full max-w-[860px] mx-auto">
          {/* Connected segmented category filter */}
          <div className="overflow-x-auto pb-2 mb-6">
            <div
              role="tablist"
              aria-label="行程分类筛选"
              className="inline-flex p-1 rounded-xl bg-[#EEF2F7]"
            >
              {tabs.map((tab) => {
                const active = filter === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setFilter(tab.id)}
                    className={`interactive-surface h-9 px-2.5 sm:px-3.5 rounded-lg text-[13px] font-medium whitespace-nowrap flex items-center gap-1.5 cursor-pointer ${
                      active
                        ? 'bg-white text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.06)]'
                        : 'text-[#475569] hover:text-[#0F172A]'
                    }`}
                  >
                    <span>{tab.label}</span>
                    <span
                      className={`tabular ${
                        active ? 'text-[#2563EB]' : 'text-[#64748B]'
                      }`}
                    >
                      {tab.count}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {isCurrentFilterEmpty ? (
            <div className="surface-card rounded-2xl py-16 px-6 text-center">
              <h2 className="text-[18px] font-semibold text-[#0F172A]">
                当前分类暂无预订记录
              </h2>
              <p className="mt-2 text-[15px] text-[#475569]">
                您可以随时告诉旅行助手您的出行时间与目的地，由 MORA 为您查询并协助预订。
              </p>
              <button
                type="button"
                onClick={() =>
                  onAskAssistant(
                    filter === 'cars'
                      ? '帮我查询目的地有哪些可选的租车服务？'
                      : filter === 'hotels'
                        ? '帮我推荐并查询可预订的酒店。'
                        : filter === 'flights'
                          ? '帮我查询近期从广州或深圳出发的航班。'
                          : '帮我规划一次接下来的周末短途旅行。',
                  )
                }
                className="interactive-surface mt-5 h-10 px-5 rounded-xl bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-[15px] font-medium cursor-pointer"
              >
                让 MORA 协助规划
              </button>
            </div>
          ) : (
            <div className="space-y-9 pb-10">
              {showFlights && flights.length > 0 && (
                <section aria-label="航班行程" className="space-y-3.5">
                  <div className="flex items-baseline justify-between px-1">
                    <h2 className="text-[18px] font-semibold text-[#0F172A]">
                      航班机票
                    </h2>
                    <span className="text-[13px] text-[#64748B] tabular">
                      共 {flights.length} 段航程
                    </span>
                  </div>
                  <div className="space-y-3.5">
                    {flights.map((flight) => (
                      <FlightCard
                        key={`${flight.ticket_no}-${flight.flight_id}`}
                        flight={flight}
                        onAskAssistant={onAskAssistant}
                      />
                    ))}
                  </div>
                </section>
              )}

              {showHotels && hotels.length > 0 && (
                <section aria-label="酒店预订" className="space-y-3.5">
                  <div className="flex items-baseline justify-between px-1">
                    <h2 className="text-[18px] font-semibold text-[#0F172A]">
                      酒店住宿
                    </h2>
                    <span className="text-[13px] text-[#64748B] tabular">
                      共 {hotels.length} 笔记录
                    </span>
                  </div>
                  <div className="space-y-3.5">
                    {hotels.map((hotel) => (
                      <HotelCard
                        key={hotel.booking_id}
                        hotel={hotel}
                        onAskAssistant={onAskAssistant}
                      />
                    ))}
                  </div>
                </section>
              )}

              {showCars && cars.length > 0 && (
                <section aria-label="租车服务" className="space-y-3.5">
                  <div className="flex items-baseline justify-between px-1">
                    <h2 className="text-[18px] font-semibold text-[#0F172A]">
                      租车服务
                    </h2>
                    <span className="text-[13px] text-[#64748B] tabular">
                      共 {cars.length} 项
                    </span>
                  </div>
                  <div className="space-y-3">
                    {cars.map((car) => (
                      <CarCard
                        key={car.id}
                        car={car}
                        onAskAssistant={onAskAssistant}
                      />
                    ))}
                  </div>
                </section>
              )}

              {showExcursions && excursions.length > 0 && (
                <section aria-label="景点活动" className="space-y-3.5">
                  <div className="flex items-baseline justify-between px-1">
                    <h2 className="text-[18px] font-semibold text-[#0F172A]">
                      当地景点与活动
                    </h2>
                    <span className="text-[13px] text-[#64748B] tabular">
                      共 {excursions.length} 项
                    </span>
                  </div>
                  <div className="space-y-3">
                    {excursions.map((item) => (
                      <ExcursionCard
                        key={item.id}
                        item={item}
                        onAskAssistant={onAskAssistant}
                      />
                    ))}
                  </div>
                </section>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

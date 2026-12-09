export interface User {
  user_id: string;
  email: string;
  display_name: string;
  passenger_id: string;
  membership_tier: string;
  avatar_color: string;
  is_demo: boolean;
  demo_summary: string;
  created_at: string;
}

export interface SessionSummary {
  session_id: string;
  title: string;
  archived: boolean;
  has_pending_action: boolean;
  message_count: number;
  last_preview: string;
  created_at: string;
  updated_at: string;
}

export interface ChatTurn {
  timestamp: string;
  user_message: string;
  ai_response: string;
  kind?: 'chat' | 'decision';
  decision?: 'approve' | 'reject';
}

export interface PendingActionField {
  label: string;
  value: string;
}

export interface PendingActionItem {
  id: string;
  title: string;
  subtitle: string;
  category: string;
  kind?: 'hotel' | 'flight' | 'car' | 'excursion' | 'generic';
  tone: 'confirm' | 'danger';
  confirm_label?: string;
  cancel_label?: string;
  summary?: Record<string, unknown> | null;
  fields: PendingActionField[];
}

export interface PendingAction {
  node: string | null;
  timestamp: number | null;
  items: PendingActionItem[];
}

export interface SessionDetail {
  session: SessionSummary;
  messages: ChatTurn[];
  pending_action: PendingAction | null;
}

export interface AirportMeta {
  code: string;
  city: string;
  airport: string;
}

export interface FlightTrip {
  ticket_no: string;
  book_ref: string;
  flight_id: number;
  flight_no: string;
  departure: AirportMeta;
  arrival: AirportMeta;
  scheduled_departure: string;
  scheduled_arrival: string;
  duration_label: string;
  status: string;
  status_label: string;
  fare_conditions: string;
  fare_label: string;
  seat_no: string;
  aircraft_code: string;
}

export interface HotelTrip {
  booking_id: number;
  hotel_id: number;
  name: string;
  location: string;
  price_tier: string;
  price_tier_label: string;
  description: string;
  checkin_date: string;
  checkout_date: string;
  nights: number;
  room_count: number;
  status: string;
  status_label: string;
}

export interface CarTrip {
  id: number;
  name: string;
  location: string;
  price_tier: string;
  price_tier_label: string;
  start_date: string;
  end_date: string;
}

export interface ExcursionTrip {
  id: number;
  name: string;
  location: string;
  keywords: string[];
  details: string;
}

export interface TripsPayload {
  passenger_id: string;
  summary: {
    total: number;
    flights: number;
    hotels: number;
    cars: number;
    excursions: number;
  };
  flights: FlightTrip[];
  hotels: HotelTrip[];
  cars: CarTrip[];
  excursions: ExcursionTrip[];
}

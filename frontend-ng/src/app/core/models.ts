export interface Product { id: number; name: string; price: number; cost?: number; category: string; is_active?: boolean; sort_order?: number; }
export interface OrderItem { product_name: string; quantity: number; product_id?: number; unit_price?: number; }
export interface Order {
  id: number; order_no: string; status: string; total: number; created_at?: string;
  customer_name?: string; notes?: string; accessibility_needs?: string; payment_method?: string;
  announced?: boolean; items?: OrderItem[];
}
export interface OrderStats { paid?: number; preparing?: number; ready?: number; pending_payment?: number; today_count?: number; today_revenue?: number; open_support?: number; }
export interface StaffTask {
  task_id: string; order_id: number; order_no: string; light: 'red' | 'yellow' | 'green'; light_emoji: string; light_label: string;
  machine_button: string | number; machine_hint: string; product_name: string; cup_index: number; total_cups: number; wait_min: number;
  accessibility_needs?: string;
}
export interface TaskCard { id: string; order_id?: number; job_id?: string; card_type: string; title: string; steps?: string[]; steps_json?: string; priority_color?: string; status?: string; }
export interface MachineJob { id: string; order_id?: number; status: string; product_name?: string; created_at?: string; error?: string; [k: string]: unknown; }
export interface StaffQueue {
  tasks: StaffTask[]; focus: StaffTask | null; counts: { red: number; yellow: number; green: number }; generated_at?: string;
  task_cards?: TaskCard[]; queue_held?: boolean; jobs_queued?: MachineJob[];
}
export interface SupportMessage { sender: 'customer' | 'manager' | 'system'; content: string; mode?: string; created_at?: string; }
export interface SupportSession { id: number; status: string; customer_name?: string; subject?: string; preferred_mode?: string; last_message?: SupportMessage; messages?: SupportMessage[]; }
export interface ChatTurn { role: 'user' | 'assistant'; content: string; }
export interface AiAction { type: string; product_id?: number; quantity?: number; method?: string; notes?: string; name?: string; }

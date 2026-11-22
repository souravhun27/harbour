import type { LucideIcon } from "lucide-react";
import {
  Activity,
  BadgeCheck,
  Bell,
  Building2,
  CalendarCheck,
  ChartColumn,
  Circle,
  CircleUser,
  ClipboardList,
  Crown,
  DoorOpen,
  Globe,
  HardHat,
  History,
  Info,
  LayoutDashboard,
  LifeBuoy,
  Megaphone,
  MessageSquare,
  QrCode,
  Route,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Sofa,
  UserCog,
  UserPlus,
  Users,
  Wrench,
} from "lucide-react";

// Dashboard widgets keep their icon even when a manager renames them.
const WIDGET_ICONS: Record<string, LucideIcon> = {
  announcements: Megaphone,
  maintenance: Wrench,
  information: Info,
  bookings: CalendarCheck,
  conversations: MessageSquare,
  spaces: Sofa,
  buildings: Building2,
  members: UserPlus,
  "qr-codes": QrCode,
  analytics: ChartColumn,
  notifications: Bell,
};

// Order matters: the first matching phrase wins.
const LABEL_ICONS: Array<[string, LucideIcon]> = [
  ["overview", LayoutDashboard],
  ["people", Users],
  ["invite", UserPlus],
  ["members", UserPlus],
  ["co-admin", ShieldCheck],
  ["owner area", Crown],
  ["position", BadgeCheck],
  ["team", Route],
  ["manager", UserCog],
  ["staff", HardHat],
  ["repair history", History],
  ["request history", History],
  ["history", History],
  ["building information", Info],
  ["building", Building2],
  ["maintenance", Wrench],
  ["room issue", Wrench],
  ["assigned work", Wrench],
  ["operations", Wrench],
  ["work summary", ClipboardList],
  ["booking", CalendarCheck],
  ["shared space", Sofa],
  ["common room", Sofa],
  ["space", DoorOpen],
  ["report", ChartColumn],
  ["analytics", ChartColumn],
  ["activity", Activity],
  ["setting", Settings],
  ["support", LifeBuoy],
  ["platform", Globe],
  ["account", CircleUser],
  ["customi", SlidersHorizontal],
  ["dashboard", SlidersHorizontal],
  ["announcement", Megaphone],
  ["message", MessageSquare],
  ["qr", QrCode],
  ["notification", Bell],
];

export function navIconFor(label: string, widget?: string): LucideIcon {
  if (widget && WIDGET_ICONS[widget]) return WIDGET_ICONS[widget];
  const text = label.toLowerCase();
  return LABEL_ICONS.find(([phrase]) => text.includes(phrase))?.[1] ?? Circle;
}

export function NavIcon({ label, widget }: { label: string; widget?: string }) {
  const Icon = navIconFor(label, widget);
  return (
    <span className="workspace-nav-icon" aria-hidden="true">
      <Icon size={18} strokeWidth={1.9} />
    </span>
  );
}

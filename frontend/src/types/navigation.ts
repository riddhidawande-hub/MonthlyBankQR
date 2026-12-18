export type NavSectionId =
  | "overview"
  | "upload-statement"
  | "spending-insights"
  | "monthly-report"
  | "qr"
  | "auto-scheduling";

export interface NavSection {
  id: NavSectionId;
  label: string;
  subtitle: string;
}

export const NAV_SECTIONS: NavSection[] = [
  {
    id: "overview",
    label: "Overview",
    subtitle: "Portfolio cashflow, net balance & recent activity",
  },
  {
    id: "upload-statement",
    label: "Upload Statement",
    subtitle: "Import CSV, Excel, or PDF bank statements",
  },
  {
    id: "spending-insights",
    label: "Spending Insights",
    subtitle: "Category breakdown, anomaly alerts & forecasts",
  },
  {
    id: "monthly-report",
    label: "Monthly Report",
    subtitle: "Structured monthly summaries & PDF exports",
  },
  {
    id: "qr",
    label: "QR",
    subtitle: "Monthly report QR code generation and cryptographic verification",
  },
  {
    id: "auto-scheduling",
    label: "Auto Scheduling",
    subtitle: "Automated monthly report & digest schedules",
  },
];

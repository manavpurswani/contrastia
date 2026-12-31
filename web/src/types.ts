export type Status = "fresh" | "stale" | "estimated" | "restated" | "missing" | "suspect" | "sample";

export interface Rec {
  id: string;
  value: number | null;
  unit: string;
  period: string;
  provider: string;
  status: Status | string;
  retrieved_at: string;
  known_at: string;
  note?: string | null;
  versions?: number;
}

export type ViewId = "morning" | "security" | "valuation" | "portfolio" | "macro" | "journal" | "research" | "screener" | "sources" | "privacy" | "terms";

export const VIEWS: { id: ViewId; key: string }[] = [
  { id: "morning", key: "1" },
  { id: "security", key: "2" },
  { id: "valuation", key: "3" },
  { id: "portfolio", key: "4" },
  { id: "macro", key: "5" },
  { id: "journal", key: "6" },
  { id: "research", key: "7" },
  { id: "screener", key: "8" },
  { id: "sources", key: "9" },
];

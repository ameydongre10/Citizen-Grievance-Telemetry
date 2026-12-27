import type { Category } from "@/lib/types";

export const CATEGORY_LABELS: Record<Category, string> = {
  garbage: "Garbage & Sanitation",
  water_sewage: "Water & Sewage",
  pothole: "Roads & Potholes",
  streetlight: "Streetlights",
  other: "Other Civic Issue",
};

export function formatCategoryLabel(category: Category): string {
  return CATEGORY_LABELS[category] ?? category;
}

export function shortUuid(id: string): string {
  return id.slice(0, 8).toUpperCase();
}

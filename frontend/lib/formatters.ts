import type { DishVegType, OrderStatus } from "./types";

export const SUPPORTED_CITIES = [
  "Bengaluru",
  "Chennai",
  "Delhi",
  "Hyderabad",
  "Mumbai",
  "Pune",
] as const;

export function formatInr(amount: number): string {
  return `₹${amount.toLocaleString("en-IN")}`;
}

export function formatDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString("en-IN", {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}

export function dietBadgeClass(vegType: DishVegType): string {
  if (vegType === "veg") return "badge badge-green";
  if (vegType === "egg") return "badge badge-amber";
  return "badge badge-red";
}

export function dietLabel(vegType: DishVegType): string {
  if (vegType === "veg") return "Veg";
  if (vegType === "egg") return "Egg";
  return "Non-Veg";
}

export function orderStatusBadgeClass(status: OrderStatus): string {
  if (status === "DELIVERED") return "badge badge-green";
  if (status === "CANCELLED") return "badge badge-red";
  if (status === "PLACED" || status === "ACCEPTED") return "badge badge-neutral";
  return "badge badge-amber";
}

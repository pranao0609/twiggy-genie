import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Twiggy Genie — AI Food-Ordering Assistant",
  description:
    "MCP-native AI food-ordering assistant built with Next.js, FastAPI, PostgreSQL, and LangGraph.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

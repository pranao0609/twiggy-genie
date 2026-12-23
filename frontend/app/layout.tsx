import type { Metadata } from "next";
import { Navbar } from "@/components/Navbar";
import "./globals.css";

export const metadata: Metadata = {
  title: "Twiggy Genie — Your Personal AI Food Assistant",
  description:
    "MCP-native AI food-ordering platform with deterministic safety guardrails, multi-turn Genie chat, and secure checkout.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Navbar />
        <main className="app-container">{children}</main>
        <footer className="footer">
          Twiggy Genie · India AI Open Round 2 · Prices, dietary safety, and confirmations verified server-side.
        </footer>
      </body>
    </html>
  );
}

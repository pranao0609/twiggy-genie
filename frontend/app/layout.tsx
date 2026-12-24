import Link from "next/link";
import type { Metadata } from "next";
import { BrandMarkIcon } from "@/components/Icons";
import { Navbar } from "@/components/Navbar";
import "./globals.css";

export const metadata: Metadata = {
  title: "Twiggy Genie — Food Ordering Built for Dietary Safety",
  description:
    "Discover restaurants, order conversationally, verify dietary and allergen safety, and track every delivery in real time.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Navbar />
        <main className="app-container">{children}</main>
        <footer className="footer">
          <div className="footer-inner">
            <div>
              <Link href="/" className="brand-mark">
                <BrandMarkIcon className="brand-icon" />
                <span>Twiggy Genie</span>
              </Link>
              <p className="muted text-sm mt-1" style={{ maxWidth: "38ch" }}>
                Everyday food ordering with verified dietary preferences, transparent pricing, and
                live order tracking.
              </p>
            </div>
            <div>
              <div className="footer-heading">Explore</div>
              <div className="footer-links">
                <Link href="/restaurants">Restaurants</Link>
                <Link href="/genie">Order with Genie</Link>
                <Link href="/orders">Order history</Link>
              </div>
            </div>
            <div>
              <div className="footer-heading">Account</div>
              <div className="footer-links">
                <Link href="/profile">Preferences & addresses</Link>
                <Link href="/cart">Your cart</Link>
                <Link href="/login">Log in</Link>
              </div>
            </div>
          </div>
          <div className="footer-bottom">
            <span>© 2026 Twiggy Genie. All rights reserved.</span>
            <span>Prices, dietary safety, and order confirmations are verified before placement.</span>
          </div>
        </footer>
      </body>
    </html>
  );
}

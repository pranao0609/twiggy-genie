"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { authApi, getStoredToken, setStoredToken } from "@/lib/api";

const NAV_ITEMS = [
  { href: "/genie", label: "Genie" },
  { href: "/restaurants", label: "Restaurants" },
  { href: "/cart", label: "Cart" },
  { href: "/orders", label: "Orders" },
  { href: "/profile", label: "Profile" },
];

export function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const [signedIn, setSignedIn] = useState(false);

  useEffect(() => {
    setSignedIn(Boolean(getStoredToken()));
  }, [pathname]);

  async function handleLogout() {
    await authApi.logout();
    setStoredToken(null);
    setSignedIn(false);
    router.push("/login");
  }

  return (
    <header className="navbar">
      <nav className="nav-inner" aria-label="Primary navigation">
        <Link href="/" className="brand-mark">
          <span className="brand-dot" aria-hidden="true" />
          Twiggy Genie
        </Link>

        <div className="nav-links">
          {NAV_ITEMS.map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`nav-link${active ? " nav-link-active" : ""}`}
              >
                {item.label}
              </Link>
            );
          })}

          {signedIn ? (
            <button type="button" onClick={handleLogout} className="btn btn-secondary btn-sm">
              Logout
            </button>
          ) : (
            <>
              <Link href="/login" className="btn btn-secondary btn-sm">
                Log in
              </Link>
              <Link href="/signup" className="btn btn-primary btn-sm">
                Sign up
              </Link>
            </>
          )}
        </div>
      </nav>
    </header>
  );
}

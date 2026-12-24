"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  BrandMarkIcon,
  CartIcon,
  ReceiptIcon,
  SparkIcon,
  StoreIcon,
  UserIcon,
} from "@/components/Icons";
import { authApi, getStoredToken, setStoredToken } from "@/lib/api";

const NAV_ITEMS = [
  { href: "/genie", label: "Genie", Icon: SparkIcon },
  { href: "/restaurants", label: "Restaurants", Icon: StoreIcon },
  { href: "/cart", label: "Cart", Icon: CartIcon },
  { href: "/orders", label: "Orders", Icon: ReceiptIcon },
  { href: "/profile", label: "Profile", Icon: UserIcon },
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
    <>
      <header className="navbar">
        <nav className="nav-inner" aria-label="Primary navigation">
          <Link href="/" className="brand-mark">
            <BrandMarkIcon className="brand-icon" />
            <span>Twiggy Genie</span>
          </Link>

          <div className="nav-links">
            {NAV_ITEMS.map(({ href, label, Icon }) => {
              const active = pathname === href || pathname.startsWith(`${href}/`);
              return (
                <Link
                  key={href}
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={`nav-link${active ? " nav-link-active" : ""}`}
                >
                  <Icon width={16} height={16} />
                  <span>{label}</span>
                </Link>
              );
            })}
          </div>

          <div className="nav-actions">
            {signedIn ? (
              <button type="button" onClick={handleLogout} className="btn btn-secondary btn-sm">
                Log out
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

      <nav className="mobile-bottom-nav" aria-label="Mobile navigation">
        {NAV_ITEMS.map(({ href, label, Icon }) => {
          const active = pathname === href || pathname.startsWith(`${href}/`);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={`mobile-nav-item${active ? " mobile-nav-item-active" : ""}`}
            >
              <Icon width={18} height={18} />
              <span>{label}</span>
            </Link>
          );
        })}
      </nav>
    </>
  );
}

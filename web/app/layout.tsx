import type { Metadata } from "next";
import "./globals.css";

// The description below is the canonical one-liner from docs/ABOUT.md, gated by
// tests/test_core.py::test_about_copy_is_single_sourced. Edit it there, not here.
const title = "ENSO Macro Risk Desk";
const description =
  "When the ENSO cycle shifts, which commodity and sector exposures to reposition, and which of those links are causally real rather than spurious.";

export const metadata: Metadata = {
  // Preview images need an absolute URL; this is the base they resolve against.
  metadataBase: new URL("https://el-nino-green.vercel.app"),
  title,
  description,
  openGraph: {
    type: "website",
    url: "/",
    siteName: title,
    title,
    description,
    images: [
      {
        url: "/assets/preview.png",
        width: 1200,
        height: 630,
        alt: "Pacific sea-surface temperature anomaly map under the desk's name",
      },
    ],
  },
  twitter: { card: "summary_large_image" },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

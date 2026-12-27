import type { Metadata } from "next";
import "./globals.css";
import { FAQ } from "./faq";

// The description below is the canonical one-liner from docs/ABOUT.md, gated by
// tests/test_core.py::test_about_copy_is_single_sourced. Edit it there, not here.
const title = "ENSO Macro Risk Desk";
const description =
  "When the ENSO cycle shifts, which commodity and sector exposures to reposition, and which of those links are causally real rather than spurious.";

export const metadata: Metadata = {
  // Preview images need an absolute URL; this is the base they resolve against.
  metadataBase: new URL("https://el-nino-green.vercel.app"),
  title: `${title}: El Niño commodity risk, causally tested`,
  description,
  alternates: { canonical: "/" },
  // Search Console ownership. Public by design; removing it un-verifies the site.
  verification: { google: "8nIC4IylYyqSa1laSOxZYBM9Jf4IEO5KvVal7q3tcWs" },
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

const structuredData = {
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "WebApplication",
      name: title,
      description,
      url: "https://doginfantry-enso-macro-risk-desk.hf.space/",
      image: "https://el-nino-green.vercel.app/assets/preview.png",
      applicationCategory: "FinanceApplication",
      operatingSystem: "Any",
      isAccessibleForFree: true,
      offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
      author: { "@type": "Person", name: "Anklesh Rawat", url: "https://github.com/DogInfantry" },
      sameAs: [
        "https://github.com/DogInfantry/El_Nino",
        "https://huggingface.co/spaces/DogInfantry/enso-macro-risk-desk",
      ],
    },
    {
      "@type": "FAQPage",
      mainEntity: FAQ.map(({ q, a }) => ({
        "@type": "Question",
        name: q,
        acceptedAnswer: { "@type": "Answer", text: a },
      })),
    },
  ],
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        {children}
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(structuredData) }}
        />
      </body>
    </html>
  );
}

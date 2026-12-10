import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Montgomery Crime Insights | Open data, made clearer",
  description: "Explore aggregated, public Montgomery County crime records with careful context, interactive charts, and transparent methodology.",
  applicationName: "Montgomery Crime Insights",
  openGraph: {
    title: "Montgomery Crime Insights",
    description: "A thoughtful, interactive exploration of Montgomery County public crime data.",
    type: "website",
  },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}

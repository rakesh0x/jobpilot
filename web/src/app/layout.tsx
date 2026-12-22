import type { Metadata } from "next";
import { Archivo, B612_Mono } from "next/font/google";
import { Providers } from "@/lib/providers";
import "./globals.css";

const archivo = Archivo({
  variable: "--font-archivo",
  subsets: ["latin"],
  axes: ["wdth"],
});

// Drawn for cockpit displays; used only for scores and counts.
const b612 = B612_Mono({
  variable: "--font-b612",
  subsets: ["latin"],
  weight: ["400", "700"],
});

export const metadata: Metadata = {
  title: "JobPilot",
  description: "Job openings from public boards, scored against your resume.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" suppressHydrationWarning className={`${archivo.variable} ${b612.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}

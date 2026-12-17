import "./style.css";
import "./account.css";
import "./operations.css";
import "./commerce.css";
import "./office.css";
import type { Metadata } from "next";
export const metadata: Metadata = {
  title: "EnterpriseOS | Operations",
  description: "Purchasing and material planning workspace",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

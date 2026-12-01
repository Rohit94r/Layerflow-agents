import { redirect } from "next/navigation";

/** Settings live on their own pages (workspace, members, usage & plan, audit log); /settings opens the first. */
export default function SettingsIndex() {
  redirect("/settings/workspace");
}

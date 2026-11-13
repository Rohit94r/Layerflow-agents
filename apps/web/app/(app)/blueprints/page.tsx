import { redirect } from "next/navigation";

// Blueprints were renamed to Packages.
export default function BlueprintsPage() {
  redirect("/packages");
}

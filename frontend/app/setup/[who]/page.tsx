import { notFound } from "next/navigation";
import Setup, { PROFILES, setupMetadata } from "@/components/Setup";

export const dynamic = "force-dynamic";
type Props = { params: Promise<{ who: string }>; searchParams: Promise<{ list?: string | string[] }> };

/** "home" is /setup itself. */
const profile = (who: string) => PROFILES.find((p) => p.who === who && who !== "home")?.who ?? notFound();

export async function generateMetadata({ params }: Props) {
  return setupMetadata(profile((await params).who));
}

export default async function Page({ params, searchParams }: Props) {
  return <Setup who={profile((await params).who)} wanted={[(await searchParams).list].flat()[0]} />;
}

import Setup, { setupMetadata } from "@/components/Setup";

export const dynamic = "force-dynamic";
export const generateMetadata = () => setupMetadata("home");

export default async function Page({ searchParams }: { searchParams: Promise<{ list?: string | string[] }> }) {
  return <Setup who="home" wanted={[(await searchParams).list].flat()[0]} />;
}

import type { Metadata } from "next";
import Link from "@/components/SiteLink";
import { CatRoll } from "@/components/CatScene";
import { getT } from "@/lib/locale";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getT();
  return { alternates: { canonical: "/about" },
    title: t("About", "Hakkında"),
    description: t("Who builds Cat-Egory, why an open categorisation of the web matters, and the rules we follow.",
                   "Cat-Egory'yi kim geliştiriyor, açık bir web kategorilendirmesi neden önemli ve hangi kurallara uyuyoruz."),
  };
}

const PRINCIPLES_TR: [string, string][] = [
  ["Varsayılan olarak açık",
   "Kategoriler ve taksonomi CC BY 4.0, kod Apache-2.0 lisansıyla yayımlanır. Veriyi kendi projenizde kullanabilirsiniz."],
  ["Önemli olduğunda bir insan karar verir",
   "Ana kategorilerin çoğunu yapay zekâ belirler. Çok ziyaret edilen sitelerde emin olmadığı cevaplar, tehlike belirtisi taşıyan marka taklitleri ve tehditler bir kişiye gider. Yapay zekâ bir insan kararını değiştiremez. Bir modelin \"oltalama\" demesi tehdit işareti koymaz, yalnızca inceleme açar."],
  ["Her etiketin bir kaynağı var",
   "Her kategori yapay zekâdan mı, bir inceleyiciden mi, topluluktan mı yoksa bir kuraldan mı geldiğini gösterir. Eski etiketler de geçmişte saklanır."],
  ["Web sitelerine saygı",
   "Tarayıcımız bot olduğunu söyler, robots.txt'ye uyar ve yalıtılmış bir ortamda çalışır. Sitelerin ekran görüntüleri ve HTML'i yayımlanmaz."],
];

const PRINCIPLES: [string, string][] = [
  ["Open by default",
   "The categories and the taxonomy are published under CC BY 4.0 and the code under Apache-2.0. You can use the data in your own project."],
  ["A person decides when it matters",
   "The AI sets most main categories. Its unsure answers about well-known sites, brand look-alikes with any sign of danger, and threats go to a person. The AI cannot change a person's decision. A model saying \"phishing\" sets no threat flag, it only opens a review."],
  ["Every label has a source",
   "Each category shows whether it came from the AI, a reviewer, the community or a rule. Old labels stay in the history."],
  ["Respect for websites",
   "Our crawler says it is a bot, obeys robots.txt and runs in a sandbox. Screenshots and HTML of websites are not published."],
];

export default async function About() {
  const { locale } = await getT();
  if (locale === "tr") return <AboutTr />;
  return (
    <div className="about">
      <section className="hero">
        <div className="hero-text">
          <h1>About <em>Cat-Egory</em></h1>
          <p className="lead">An independent, open project that sorts the world&apos;s websites into an open, versioned set of
            categories — and shows its work.</p>
        </div>
        <figure className="kostum">
          <CatRoll />
          <figcaption className="cat-name">Mr Kostüm</figcaption>
        </figure>
      </section>

      <h2>Why it exists</h2>
      <div className="panel stack">
        <p>Knowing what a website is matters every day: DNS filters at schools and homes, security teams triaging alerts,
          researchers studying the web. The lists that answer this today are mostly closed and paid. You cannot see why
          a site got its label, and you cannot fix it when it is wrong.</p>
        <p>Cat-Egory is an open alternative: every label shows where it came from, and anyone can report a wrong one.</p>
      </div>

      <h2>Rules it follows</h2>
      <ul className="principles">
        {PRINCIPLES.map(([title, text]) => (
          <li key={title} className="panel"><h3>{title}</h3><p className="muted">{text}</p></li>
        ))}
      </ul>

      <h2>Who builds it</h2>
      <div className="panel stack">
        <p>Cat-Egory is an independent open-source project started in Türkiye by <b>Ahmet Çetin</b>
          (<a href="https://github.com/L4zyK0ala" rel="noopener">@L4zyK0ala</a> on GitHub), who also maintains it. It pays
          special attention to Turkish websites and to an early warning for phishing sites that imitate Turkish banks and
          public services.</p>
        <p className="muted">Classification uses language models served by the EVREN platform. Cat-Egory is not
          affiliated with or endorsed by EVREN.</p>
        <p className="muted">Much of the code and of the text on this site was written with AI help and checked by
          Ahmet.</p>
      </div>

      <h2>How you can help</h2>
      <div className="grid2">
        <div className="panel stack">
          <h3>Fix the data</h3>
          <p className="muted">Look up a site and report a wrong category from its page, or suggest a site we have not
            seen yet.</p>
          <p className="row"><Link href="/">Look up a site →</Link><Link href="/submit">Suggest a site →</Link></p>
        </div>
        <div className="panel stack">
          <h3>Use the data</h3>
          <p className="muted">Download categories as TXT, hosts, CSV, JSON or DNS RPZ files, or query the REST API.
            Please credit &ldquo;Cat-Egory contributors&rdquo;.</p>
          <p className="row"><Link href="/feeds">Feeds →</Link><Link href="/categories">Categories →</Link></p>
        </div>
      </div>
    </div>
  );
}

function AboutTr() {
  return (
    <div className="about">
      <section className="hero">
        <div className="hero-text">
          <h1><em>Cat-Egory</em> Hakkında</h1>
          <p className="lead">Dünyadaki web sitelerini açık ve sürümlü bir kategori kümesine ayıran, bunu nasıl yaptığını da
            gösteren bağımsız ve açık bir proje.</p>
        </div>
        <figure className="kostum">
          <CatRoll />
          <figcaption className="cat-name">Mr Kostüm</figcaption>
        </figure>
      </section>

      <h2>Neden var</h2>
      <div className="panel stack">
        <p>Bir sitenin ne olduğunu bilmek her gün önemli: okullarda ve evlerde DNS filtreleri, alarmları ayıklayan güvenlik
          ekipleri, interneti inceleyen araştırmacılar. Bugün bu soruyu cevaplayan listeler çoğunlukla kapalı ve ücretli.
          Bir sitenin neden o etiketi aldığını göremiyor, yanlışsa düzeltemiyorsunuz.</p>
        <p>Cat-Egory açık bir alternatif. Her etiketin nereden geldiği görünür ve yanlış bir etiketi herkes bildirebilir.</p>
      </div>

      <h2>Uyduğu kurallar</h2>
      <ul className="principles">
        {PRINCIPLES_TR.map(([title, text]) => (
          <li key={title} className="panel"><h3>{title}</h3><p className="muted">{text}</p></li>
        ))}
      </ul>

      <h2>Kim geliştiriyor</h2>
      <div className="panel stack">
        <p>Cat-Egory, Türkiye&apos;de <b>Ahmet Çetin</b> (GitHub&apos;da{" "}
          <a href="https://github.com/L4zyK0ala" rel="noopener">@L4zyK0ala</a>) tarafından başlatılan ve geliştirilen bağımsız
          bir açık kaynak projedir. Türk web sitelerine ve Türk bankalarını, kamu hizmetlerini taklit eden oltalama sitelerine
          karşı erken uyarıya özel önem verir.</p>
        <p className="muted">Sınıflandırma, EVREN platformunun sunduğu dil modelleriyle yapılır. Cat-Egory&apos;nin EVREN ile
          bir bağı yoktur ve EVREN tarafından onaylanmış değildir.</p>
        <p className="muted">Kodun ve bu sitedeki metinlerin büyük kısmı yapay zekâ yardımıyla yazıldı ve Ahmet tarafından
          gözden geçirildi.</p>
      </div>

      <h2>Nasıl yardım edebilirsiniz</h2>
      <div className="grid2">
        <div className="panel stack">
          <h3>Veriyi düzeltin</h3>
          <p className="muted">Bir siteye bakın ve sayfasından yanlış bir kategoriyi bildirin ya da henüz görmediğimiz bir
            siteyi önerin.</p>
          <p className="row"><Link href="/">Site Ara →</Link><Link href="/submit">Site Öner →</Link></p>
        </div>
        <div className="panel stack">
          <h3>Veriyi kullanın</h3>
          <p className="muted">Kategorileri TXT, hosts, CSV, JSON veya DNS RPZ dosyası olarak indirin ya da REST API&apos;yi
            sorgulayın. Lütfen &ldquo;Cat-Egory contributors&rdquo; diye kaynak gösterin.</p>
          <p className="row"><Link href="/feeds">Listeler →</Link><Link href="/categories">Kategoriler →</Link></p>
        </div>
      </div>
    </div>
  );
}

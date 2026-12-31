# Roadmap

Rewritten on 31 December 2026. The earlier version described how the platform was built and had stopped being true.

**Where this goes.** Cat-Egory can already do a lot. The next work is about others being able to depend on it: a school, a
company or an internet provider that puts a list into its resolver has to know that the list will still be there tomorrow,
that it really came from us, and what happens when we are wrong. New features wait unless they serve that.

Steps are done in this order. A step is finished when its *done when* line is true, not on a date.

## Where it stands

| | Today |
|---|---|
| Public site and API | Live on one machine through Cloudflare Tunnel. A maintenance page covers the site when the machine is off, but not the API or the lists |
| Lists | Rebuilt every hour. Every download is served by that one machine: Cloudflare does not keep a copy |
| List integrity | SHA-256 as the ETag and an entry count, checked by [`cat-egory-dns-update`](../dns/README.md). Finds a cut-off download, does not prove who made the list |
| Backups | Every night to a second disk, encrypted to another provider, a restore test. The key for the remote copy is on the same machine |
| Containers | Each image is scanned by Trivy in CI and every day on the running stack, with a nightly patch for fixable findings |
| Release images | `cat-egory-dns` for amd64 and arm64 with build provenance |
| API contract | `/api/v1`, with a promise to keep it for 12 months after a `/v2` ([API_DESIGN.md](API_DESIGN.md)). The project still calls itself alpha |

## 1. Trust

What a security team would ask before it lets the lists into its network.

- [ ] **A backup the server cannot delete.** Whoever takes over the server today can also delete the remote copy
  ([OPERATIONS.md](OPERATIONS.md)). A copy of the database has to go somewhere the server may write to but not erase or
  overwrite for a set time.
- [ ] **The lists away from our machine.** After each build the lists are also published as plain files on a host that does not
  need our machine, and the updater falls back to it.
- [ ] **Signed lists.** A signature made with a key of its own, checked by the updater and the DNS image, with a written way to
  replace the key.
- [ ] **An active scan of the running site.** A ZAP baseline scan against a test stack in CI. The HTTP security tests that exist
  check our own expectations, not what an attacker would try.
- [ ] **Published service figures.** Age of each list, how often it could not be fetched, and how long a wrong block took to
  correct, measured and shown on the accuracy page.
- [ ] **What will not change.** One page that names the stable parts (API v1, list names and formats, category IDs), how a
  change is announced and how long the old way keeps working.
- [ ] **Licences settled.** The legal review of [DATA_LICENSE.md](../DATA_LICENSE.md) and the sources still marked
  `unverified` in `integrations/sources.yaml`.
- [ ] **If the project stops.** It is one person's work. Dated copies of the open data in a public archive, so that anyone can
  carry on from them.

*Done when* the lists can be fetched and verified while our machine is switched off, a restore from the undeletable copy has
been tried, and version 1.0 is out without the word alpha.

## 2. Count before blocking

An organisation should see what a list would do in its own network before it blocks anything.

- [ ] **A count-only mode** in the `cat-egory-dns` image and recipes for BIND, Unbound and PowerDNS: names on the list are
  counted and answered as usual.
- [ ] **Totals as metrics** (Prometheus): questions, hits by list and by category, age of the list, failed updates. No client
  address and no log of who asked for what.
- [ ] **A ready Grafana dashboard** in the repository. Many networks already have a monitoring screen and need no other.
- [ ] **A report for a period**: what would have been blocked, the names hit most, and which of them look wrong.

*Done when* the image has counted for 30 days in a real network and the report could be read without our help.

## 3. A pilot

- [ ] One organisation or internet provider runs the count-only month, then decides.
- [ ] Wrong blocks from the pilot are corrected, and the time that took is written down.
- [ ] What they looked at, and what they asked for, decides the next step.

*Done when* somebody else depends on a list in daily use and says so.

## 4. An operator's panel

For internet providers and large networks that run the lists themselves. It comes after the pilot because nobody has asked for
its screens yet.

- **Runs in the operator's network**, as an image of its own from this repository. It shares nothing with our admin console and
  sends nothing to us.
- **Shows totals**: state and age of the lists on each resolver, hits by category, names blocked most, the local allow list, a
  monthly report.
- **Knows no subscribers.** No addresses, no names, no "who visited what", and no setting that turns it on. Rare names are left
  out of the totals, because one visit can point to one person.
- **Reports a wrong block** to us only when the operator presses the button, and sends the site's name alone.

*Done when* the pilot uses it instead of asking us.

## Not planned

- **Several machines for the platform itself.** One machine carries the crawling and the API well. What must not depend on it is
  the lists, and step 1 takes care of that. This changes when measured load says so.
- **Deep packet inspection or opening TLS.** The lists work on names.
- **Collecting DNS queries** from those who use the lists.
- **Putting the admin console on the internet.** It stays behind the VPN.

## What has been built

Comments in the code still name the phases of November 2026:

| Phase | Subject | Finished |
|---|---|---|
| 1 | Architecture, database, API design, provider interface, taxonomy | 7 November |
| 2 | Accounts, API keys, rate limits, imports, audit log | 7 November |
| 3 | Sandboxed crawler behind an SSRF-safe proxy | 7 November |
| 4 | AI classification and human review | 8 November |
| 5 | Public API, block lists, website | 8 November |
| 6 | Community reports, suggestions, moderation | 7 November |
| 7 | Production: public site, monitoring, backups and their remote copy, restore drill | 11 December |

Everything since is in the [changelog](../CHANGELOG.md) by release, from 0.1.0 (16 November) to 0.7.0 (31 December). The threat
module has a list of its own in [THREATS.md](THREATS.md#roadmap).

import { useQuery } from "@tanstack/react-query";
import { z } from "zod";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { shelterSubmissionSchema } from "@/lib/contracts";

/** The shelters this member registered and where each is in verification. */
export default function MyShelters() {
  const { t, isUrdu } = useTranslation();
  const mine = useQuery({
    queryKey: ["my-shelters"],
    queryFn: ({ signal }) =>
      api("/api/v1/shelters/mine", z.array(shelterSubmissionSchema), { signal }),
    retry: false,
  });
  if (!mine.data?.length) return null;
  const badge = { pending: "warning", verified: "success", rejected: "critical" } as const;
  const label = {
    pending: "shelterPending",
    verified: "shelterVerified",
    rejected: "shelterRejected",
  } as const;
  return (
    <section className="my-shelters" aria-labelledby="my-shelters-heading">
      <h2 id="my-shelters-heading">{t("myShelterRegistrations")}</h2>
      <ul>
        {mine.data.map((item) => {
          const status = item.review?.status ?? "verified";
          return (
            <li key={item.id}>
              <strong dir="auto">{isUrdu ? item.nameUr : item.name}</strong>{" "}
              <span className={`status-badge ${badge[status]}`}>{t(label[status])}</span>
              {status === "rejected" && item.review?.note && (
                <small className="field-note">
                  {" "}
                  {t("reason")}: {item.review.note}
                </small>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

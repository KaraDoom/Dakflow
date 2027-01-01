import "server-only";
import { cache } from "react";
import { connection } from "next/server";
import { type Company, fileCompany } from "./company";
import { fromApi } from "./server";

/** company.json, with what the admin changed in the admin panel. The file alone is used while the API cannot answer. */
export const currentCompany = cache(async (): Promise<Company> => {
  if (process.env.SITE_ONLY) return fileCompany;
  await connection();
  const site = await fromApi("/public/site").catch((e) => { console.error("company details come from the file:", e); return null; });
  return { ...fileCompany, ...site?.company };
});

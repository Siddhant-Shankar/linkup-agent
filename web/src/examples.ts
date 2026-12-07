import type { Example } from './types'

const text = { type: ['string', 'null'] }

function fields(properties: Record<string, object>) {
  return { type: 'object', properties, required: Object.keys(properties), additionalProperties: false }
}

/** "CEO, HQ city" -> a schema with ceo and hq_city; undefined when nothing usable was typed. */
export function schemaFromNames(names: string): object | undefined {
  const keys = names
    .split(',')
    .map((n) => n.normalize('NFD').replace(/[^\w\s-]/g, '').trim().toLowerCase().replace(/[\s-]+/g, '_').slice(0, 64))
    .filter(Boolean)
    .slice(0, 10)
  return keys.length ? fields(Object.fromEntries(keys.map((k) => [k, text]))) : undefined
}

export const EXAMPLES: Example[] = [
  {
    label: 'Datadog’s CEO and headquarters',
    query: 'Who is the CEO of Datadog and where is it headquartered?',
    returns: 'CEO and HQ city',
    outputSchema: fields({ ceo: text, hq_city: text }),
  },
  {
    label: 'A table of 5 European companies',
    query:
      'For each company in the list, give its current CEO (both names if co-CEOs), the city of its global headquarters, and the year it was founded.',
    returns: 'a table of Parloa, Enpal, Scalable Capital, GetYourGuide and Scandit',
    outputSchema: fields({
      rows: {
        type: 'array',
        items: fields({
          company: { type: 'string' },
          ceo: { type: ['string', 'null'], description: "current CEO full name; if co-CEOs, both joined by ' and '" },
          hq_city: { type: ['string', 'null'], description: 'city of the global headquarters as the company states it' },
          founded_year: { type: ['integer', 'null'], description: 'year the company was founded' },
        }),
      },
    }),
    input: {
      data: ['Parloa', 'Enpal', 'Scalable Capital', 'GetYourGuide', 'Scandit'].map((company) => ({ company })),
    },
  },
  {
    label: 'The latest Formula 1 champion',
    query: 'Who won the most recent Formula 1 World Drivers’ Championship?',
    returns: 'driver and season',
    outputSchema: fields({ driver: text, season: text }),
  },
  {
    label: 'Mistral AI’s registered address, in French',
    query: 'Quelle est l’adresse du siège social de Mistral AI selon le registre des entreprises français ?',
    returns: 'address and SIREN number',
    outputSchema: fields({ address: text, siren: text }),
  },
  {
    label: 'A figure nobody has published',
    query: 'What was Canva’s exact net profit, in US dollars, for calendar year 2025?',
    returns: 'net profit, or “not found” with the reason',
    outputSchema: fields({ net_profit_usd: text }),
  },
]

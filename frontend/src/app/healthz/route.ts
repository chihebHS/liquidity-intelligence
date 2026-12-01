/** Container liveness probe: answers without touching the API or the database. */
export function GET() {
    return Response.json({ status: "ok" });
}

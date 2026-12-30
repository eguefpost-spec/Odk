#!/usr/bin/env python3
"""ODK — Automatisation de recherche d'emploi LinkedIn avec IA."""

import sys
import yaml
import click
from pathlib import Path
from rich.console import Console

from src.db import get_connection, upsert_job, update_status, get_jobs, log_run
from src.display import print_jobs_table, print_stats

console = Console()
APPLICATIONS = Path("data/applications")


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        return yaml.safe_load(f)


@click.group()
@click.option("--config", default=None, help="Defaut : config.local.yaml, sinon config.yaml")
@click.pass_context
def cli(ctx, config):
    ctx.ensure_object(dict)
    config = config or ("config.local.yaml" if Path("config.local.yaml").exists() else "config.yaml")
    try:
        ctx.obj["cfg"] = load_config(config)
    except FileNotFoundError:
        console.print(f"[red]Fichier de config introuvable : {config}[/red]")
        sys.exit(1)


@cli.command()
@click.option("--headless", is_flag=True, default=False)
@click.pass_context
def scan(ctx, headless):
    """Scrape LinkedIn et enregistre les nouvelles offres."""
    from src.scraper import create_browser_session, login, scrape_jobs, fetch_description
    from src.notifier import send_email

    cfg = ctx.obj["cfg"]
    conn = get_connection(cfg["database"]["path"])

    pw, browser, page = create_browser_session(headless=headless)
    try:
        console.print("[bold]Connexion a LinkedIn...[/bold]")
        login(page, cfg["linkedin"]["email"], cfg["linkedin"]["password"])

        new_jobs = []
        for job in scrape_jobs(page, cfg["search"]):
            is_new = upsert_job(conn, job)
            if is_new:
                new_jobs.append(job)
                console.print(f"  [green]+[/green] {job['title']} @ {job['company']}")

        # Recuperer les descriptions des nouvelles offres
        console.print(f"\n[cyan]Recuperation des descriptions ({len(new_jobs)} offres)...[/cyan]")
        for job in new_jobs:
            if job.get("url"):
                desc = fetch_description(page, job["url"])
                if desc:
                    conn.execute("UPDATE jobs SET description = ? WHERE id = ?", (desc[:15000], job["id"]))
                    conn.commit()

        log_run(conn, len(new_jobs), 0)
        console.print(f"\n[bold green]{len(new_jobs)} nouvelles offres trouvees[/bold green]")

        notif_cfg = cfg.get("notifications", {}).get("email", {})
        min_jobs = cfg.get("notifications", {}).get("min_jobs_to_notify", 1)
        if notif_cfg.get("enabled") and len(new_jobs) >= min_jobs:
            send_email(notif_cfg, new_jobs)

        if new_jobs:
            print_jobs_table(new_jobs, title="Nouvelles offres")
    finally:
        browser.close()
        pw.stop()


@cli.command()
@click.option("--max", "max_jobs", default=5, show_default=True, help="Nombre max d offres a traiter")
@click.pass_context
def generate(ctx, max_jobs):
    """Genere CV adapte + lettre de motivation pour les nouvelles offres via IA."""
    from src.ai_adapter import draft_application
    from src.document_generator import create_cv, create_letter, read_docx

    cfg = ctx.obj["cfg"]
    ai_cfg = cfg.get("anthropic", {})
    if not ai_cfg.get("api_key", "").startswith("sk-ant-"):
        console.print("[red]Cle API Anthropic manquante (anthropic.api_key dans la configuration)[/red]")
        sys.exit(1)

    docs = cfg.get("documents", {})
    cv_path = docs.get("cv", "cv_original.docx")
    letter_path = docs.get("lettre", "lm_exemple.docx")
    for path in (cv_path, letter_path):
        if not Path(path).exists():
            console.print(f"[red]Fichier manquant : {path} (a copier dans ce dossier)[/red]")
            sys.exit(1)
    cv_text, letter_text = read_docx(cv_path), read_docx(letter_path)

    conn = get_connection(cfg["database"]["path"])
    jobs = [j for j in get_jobs(conn, status="new") if j["description"]][:max_jobs]
    if not jobs:
        console.print("[yellow]Aucune nouvelle offre avec description. Lancez d'abord : scan[/yellow]")
        return

    for job in jobs:
        console.print(f"[bold]{job['title']}[/bold] @ {job['company']}")
        folder = APPLICATIONS / job["id"]
        folder.mkdir(parents=True, exist_ok=True)
        try:
            draft = draft_application(ai_cfg, cv_text, letter_text, job)
            create_cv(cv_path, draft, folder / "CV_adapte.docx")
            create_letter(letter_path, draft, job, folder / "Lettre_motivation.docx")
        except Exception as exc:
            console.print(f"  [red]Erreur : {exc}[/red]")
            continue
        for point in draft["points_a_verifier"]:
            console.print(f"  [yellow]A verifier :[/yellow] {point}")
        update_status(conn, job["id"], "ready", notes=" | ".join(draft["points_a_verifier"]))
        console.print(f"  [green]Documents prets[/green] : {folder}")

    console.print("\n[bold]Relisez les documents avant de lancer apply.[/bold]")


@cli.command()
@click.option("--max", "max_jobs", default=5, show_default=True)
@click.pass_context
def apply(ctx, max_jobs):
    """Remplit les candidatures simplifiees et demande confirmation avant chaque envoi."""
    from src.scraper import create_browser_session, login, apply_easy_apply

    cfg = ctx.obj["cfg"]
    conn = get_connection(cfg["database"]["path"])
    jobs = get_jobs(conn, status="ready")[:max_jobs]
    if not jobs:
        console.print("[yellow]Aucune offre prete. Lancez d'abord : generate[/yellow]")
        return

    pw, browser, page = create_browser_session(headless=False)
    applied = 0
    try:
        login(page, cfg["linkedin"]["email"], cfg["linkedin"]["password"])
        for job in jobs:
            console.print(f"\n[bold]{job['title']}[/bold] @ {job['company']}")
            folder = APPLICATIONS / job["id"]
            try:
                sent = apply_easy_apply(
                    page, job, str(folder / "CV_adapte.docx"),
                    confirm=lambda: click.confirm("  Verifiez le formulaire dans le navigateur. Envoyer ?", default=False),
                )
            except Exception as exc:
                console.print(f"  [red]Erreur : {exc}[/red]")
                sent = False
            if sent:
                update_status(conn, job["id"], "applied")
                applied += 1
                console.print("  [green]Candidature envoyee[/green]")
            else:
                update_status(conn, job["id"], "manual_needed")
                console.print(f"  [yellow]Non envoyee, a faire a la main :[/yellow] {job['url']}\n  Documents : {folder}")
        log_run(conn, 0, applied)
        console.print(f"\n[bold]{applied}/{len(jobs)} candidatures envoyees[/bold]")
    finally:
        browser.close()
        pw.stop()


@cli.command()
@click.option("--status", default=None)
@click.pass_context
def list_jobs(ctx, status):
    """Affiche les offres enregistrees."""
    cfg = ctx.obj["cfg"]
    conn = get_connection(cfg["database"]["path"])
    jobs = get_jobs(conn, status)
    if not jobs:
        console.print("[yellow]Aucune offre trouvee.[/yellow]")
        return
    print_jobs_table(jobs, title=f"Offres ({status or 'toutes'})")
    print_stats(jobs)


@cli.command()
@click.argument("job_id")
@click.argument("status", type=click.Choice(["new", "ready", "applied", "rejected", "interview", "offer", "ignored", "manual_needed"]))
@click.option("--notes", default="")
@click.pass_context
def update(ctx, job_id, status, notes):
    """Met a jour le statut d une offre."""
    cfg = ctx.obj["cfg"]
    conn = get_connection(cfg["database"]["path"])
    update_status(conn, job_id, status, notes)
    console.print(f"[green]Offre {job_id} mise a jour : {status}[/green]")


@cli.command()
@click.pass_context
def stats(ctx):
    """Affiche les statistiques."""
    cfg = ctx.obj["cfg"]
    conn = get_connection(cfg["database"]["path"])
    jobs = get_jobs(conn)
    if not jobs:
        console.print("[yellow]Aucune donnee.[/yellow]")
        return
    print_stats(jobs)
    runs = conn.execute("SELECT * FROM runs ORDER BY ran_at DESC LIMIT 5").fetchall()
    if runs:
        console.print("[bold]Dernieres executions :[/bold]")
        for r in runs:
            console.print(f"  {r['ran_at'][:16]}  {r['jobs_found']} offres  {r['jobs_applied']} candidatures")


if __name__ == "__main__":
    cli()

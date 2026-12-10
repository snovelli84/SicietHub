/* Lanciatore generico: avvia il programma indicato come figlio e resta in attesa.
   macOS dà l'accesso al disco esterno al lanciatore (e quindi ai suoi figli) quando parte da launchd.
   Uso: SICIET-Lancia programma [argomenti...]. Inoltra SIGTERM/SIGINT/SIGHUP al figlio e ne restituisce l'esito. */
#include <signal.h>
#include <stdio.h>
#include <sys/wait.h>
#include <unistd.h>
static pid_t figlio = 0;
static void inoltra(int s) { if (figlio > 0) kill(figlio, s); }
int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "uso: %s programma [argomenti]\n", argv[0]); return 2; }
    signal(SIGTERM, inoltra); signal(SIGINT, inoltra); signal(SIGHUP, inoltra);
    figlio = fork();
    if (figlio == 0) { execv(argv[1], argv + 1); perror("execv"); _exit(127); }
    int st = 0;
    while (waitpid(figlio, &st, 0) < 0) { }
    return WIFEXITED(st) ? WEXITSTATUS(st) : 128 + WTERMSIG(st);
}

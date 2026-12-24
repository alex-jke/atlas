/* Runs a command as a child process. macOS privacy protection blames the job's responsible process, and it refuses
   /bin/bash or python started by launchd in ~/Documents, ~/Desktop and ~/Downloads. This small binary stays the parent
   (spawn + wait, not exec), so a permission given to it covers the children.  Usage: atlas-launcher COMMAND [ARGS] */
#include <spawn.h>
#include <stdio.h>
#include <sys/wait.h>

extern char **environ;

int main(int argc, char **argv) {
  if (argc < 2) {
    fprintf(stderr, "usage: atlas-launcher command [args]\n");
    return 2;
  }
  pid_t pid;
  int status;
  if (posix_spawnp(&pid, argv[1], NULL, NULL, argv + 1, environ) != 0) {
    perror("atlas-launcher: posix_spawnp");
    return 1;
  }
  if (waitpid(pid, &status, 0) < 0) {
    perror("atlas-launcher: waitpid");
    return 1;
  }
  return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}

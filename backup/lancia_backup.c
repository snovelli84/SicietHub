/* Lanciatore del backup notturno: macOS dà l'accesso al disco esterno a questo programma (Accesso completo al disco),
   che a sua volta fa partire lo script Python. */
#include <stdlib.h>
int main(void) {
    return system("/usr/bin/python3 /Users/siciet_ai/SicietHub/backup/backup_siciet.py") == 0 ? 0 : 1;
}

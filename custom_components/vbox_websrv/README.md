# VirtualBox Web Service - Home Assistant Custom Component

Ta integracija ti omogoča zagon in spremljanje statusa (prižgana/ugasnjena) tvoje VirtualBox virtualne mašine, ki teče na Windows 10, direktno iz Home Assistanta.
Uporablja vgrajeni VirtualBox Web Service (SOAP API).

## Namestitev

Kopiraj celotno mapo `vbox_websrv` v svojo Home Assistant mapo `custom_components`.
Pot mora biti: `/config/custom_components/vbox_websrv`

V tvoj `configuration.yaml` dodaj naslednje vrstice in zamenjaj vrednosti s svojimi:

```yaml
switch:
  - platform: vbox_websrv
    name: "Windows 11 VM"
    host: "192.168.1.50"
    vm_name: "ImeTvojeWin11VMOdVsajEne"  # Preveri točno ime VM v VirtualBoxu!
    # port: 18083 # Privzeto je 18083, odkomentiraj če si ga spremenil
    # username: "tvoj_windows_uporabnik" # Pusti prazno, če smo izklopili avtentikacijo
    # password: "tvoje_windows_geslo" # Pusti prazno, če smo izklopili avtentikacijo
```

Ponovno zaženi Home Assistant in na namizju (Dashboardu) se ti bo ustvarilo stikalo za tvojo virtualko!

"""Crée l’exemple Atelier Trio à l’identique, sans modifier un autre fichier."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


NAME = "atelier-blocs.gdtf"
XML = """<?xml version="1.0" encoding="UTF-8"?>
<GDTF DataVersion="1.2">
  <FixtureType Name="Atelier Trio" ShortName="Trio" LongName="Atelier Trio"
      Manufacturer="Lanterne" Description="Réglette fictive pour la répétition hors ligne"
      FixtureTypeID="126ac99a-d7cf-5ad1-92b4-adb60499bc19">
    <AttributeDefinitions>
      <FeatureGroups>
        <FeatureGroup Name="Control" Pretty="Commande">
          <Feature Name="Control"/>
        </FeatureGroup>
        <FeatureGroup Name="Dimmer" Pretty="Intensité">
          <Feature Name="Dimmer"/>
        </FeatureGroup>
      </FeatureGroups>
      <Attributes>
        <Attribute Name="Control1" Pretty="Sélecteur" Feature="Control.Control"/>
        <Attribute Name="Dimmer" Pretty="Intensité" Feature="Dimmer.Dimmer"/>
      </Attributes>
    </AttributeDefinitions>
    <Models>
      <Model Name="Corps" Length="0.72" Width="0.12" Height="0.08" PrimitiveType="Cube"/>
      <Model Name="Face" Length="0.18" Width="0.09" Height="0.02" PrimitiveType="Cube"/>
    </Models>
    <Geometries>
      <Geometry Name="Rail" Model="Corps" Position="{1,0,0,0}{0,1,0,0}{0,0,1,0}{0,0,0,1}">
        <GeometryReference Name="Jardin" Geometry="Pixel"
            Position="{1,0,0,-0.24}{0,1,0,0}{0,0,1,0.05}{0,0,0,1}">
          <Break DMXOffset="3" DMXBreak="1"/>
        </GeometryReference>
        <GeometryReference Name="Centre" Geometry="Pixel"
            Position="{1,0,0,0}{0,1,0,0}{0,0,1,0.05}{0,0,0,1}">
          <Break DMXOffset="4" DMXBreak="1"/>
        </GeometryReference>
        <GeometryReference Name="Cour" Geometry="Pixel"
            Position="{1,0,0,0.24}{0,1,0,0}{0,0,1,0.05}{0,0,0,1}">
          <Break DMXOffset="5" DMXBreak="1"/>
        </GeometryReference>
      </Geometry>
      <Geometry Name="Pixel" Model="Face" Position="{1,0,0,0}{0,1,0,0}{0,0,1,0}{0,0,0,1}"/>
    </Geometries>
    <DMXModes>
      <DMXMode Name="Trio 5" Geometry="Rail" Description="Un sélecteur et trois intensités">
        <DMXChannels>
          <DMXChannel DMXBreak="1" Offset="1,2" Geometry="Rail"
              InitialFunction="Rail_Control1.Control1.Sélecteur">
            <LogicalChannel Attribute="Control1">
              <ChannelFunction Name="Sélecteur" Attribute="Control1" DMXFrom="0/2" Default="0/2">
                <ChannelSet Name="Duo" DMXFrom="0/2"/>
                <ChannelSet Name="Trio" DMXFrom="32768/2"/>
              </ChannelFunction>
            </LogicalChannel>
          </DMXChannel>
          <DMXChannel DMXBreak="Overwrite" Offset="1" Geometry="Pixel"
              InitialFunction="Pixel_Dimmer.Dimmer.Duo">
            <LogicalChannel Attribute="Dimmer" Master="Grand">
              <ChannelFunction Name="Duo" Attribute="Dimmer" DMXFrom="0/1" Default="0/1"
                  ModeMaster="Rail_Control1" ModeFrom="0/2" ModeTo="32767/2">
                <ChannelSet Name="Bas" DMXFrom="0/1"/>
                <ChannelSet Name="Haut" DMXFrom="128/1"/>
              </ChannelFunction>
              <ChannelFunction Name="Trio" Attribute="Dimmer" DMXFrom="0/1" Default="0/1"
                  ModeMaster="Rail_Control1" ModeFrom="32768/2" ModeTo="65535/2">
                <ChannelSet Name="Bas" DMXFrom="0/1"/>
                <ChannelSet Name="Milieu" DMXFrom="64/1"/>
                <ChannelSet Name="Haut" DMXFrom="192/1"/>
              </ChannelFunction>
            </LogicalChannel>
          </DMXChannel>
        </DMXChannels>
      </DMXMode>
    </DMXModes>
  </FixtureType>
</GDTF>
"""


def generate() -> bytes:
    """Garder le conteneur indépendant de l’horloge, du système et de zlib."""
    member = ZipInfo("description.xml", (2000, 1, 1, 0, 0, 0))
    member.create_system = 3
    member.external_attr = 0o100644 << 16
    member.compress_type = ZIP_STORED
    data = BytesIO()
    with ZipFile(data, "w", allowZip64=False) as archive:
        archive.writestr(member, XML.encode("utf-8"))
    return data.getvalue()


def write(path: Path) -> str:
    payload = generate()
    try:
        with path.open("xb") as stream:
            stream.write(payload)
    except FileExistsError:
        if path.is_symlink() or not path.is_file():
            raise ValueError("Fichier ordinaire attendu pour l’exemple.")
        with path.open("rb") as stream:
            if stream.read(len(payload) + 1) != payload:
                raise ValueError("Un fichier différent occupe déjà cet emplacement. Il reste intact.")
    return sha256(payload).hexdigest()


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "examples" / NAME
    try:
        print(write(target), NAME)
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None

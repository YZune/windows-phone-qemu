/* SPDX-License-Identifier: GPL-2.0-or-later */
Device (GSBI)
{
    Name (_HID, "QCOM2110")
    Name (_UID, One)
    Name (_CRS, ResourceTemplate () {
        Memory32Fixed (ReadWrite, 0x16200000, 0x20)
    })
    Name (GCNF, Package (One) {
        Package (4) { 3, 0x16200000, 0x20, 2 }
    })
    Method (CONF, 0, NotSerialized) { Return (GCNF) }
}

Device (THID)
{
    Name (_HID, "PNP0C50")
    Name (_CID, EisaId ("PNP0C50"))
    Name (_UID, One)
    Name (_DEP, Package (2) { \_SB.I2C3, \_SB.GIO0 })
    Name (_CRS, ResourceTemplate () {
        I2cSerialBus (0x004B, ControllerInitiated, 400000,
            AddressingMode7Bit, "\\_SB.I2C3", 0, ResourceConsumer)
        GpioInt (Level, ActiveLow, Exclusive, PullUp, 0,
            "\\_SB.GIO0", 0, ResourceConsumer) { 11 }
    })
    Method (_DSM, 4, Serialized)
    {
        If (Arg0 == ToUUID ("3cdff6f7-4267-4555-ad05-b30a3d8938de"))
        {
            If (Arg2 == Zero) { Return (Buffer (One) { 3 }) }
            If (Arg2 == One) { Return (One) }
        }
        Return (Buffer (One) { Zero })
    }
}

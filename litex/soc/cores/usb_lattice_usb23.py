#
# This file is part of LiteX.
#
# Copyright (c) 2024-2026 Enjoy-Digital <enjoy-digital.fr>
# SPDX-License-Identifier: BSD-2-Clause

"""
Lattice LIFCL-33U USB23 Hard IP PHY
====================================

Provides USB 3.2 Gen1 (5 Gbps SuperSpeed) + USB 2.0 High-Speed via the
hardened USB23 primitive in Lattice CrossLinkU-NX (LIFCL-33U) FPGAs.

The USB23 hard IP includes:
- DWC3-based USB controller with integrated RISC-V MCU
- USB 2.0 PHY (integrated)
- USB 3.0 PHY with CDR (integrated)
- LMMI configuration interface
- AXI4 DMA master interface

Hardware requirements:
- 60 MHz LVDS reference clock on REFINCLKEXTP/M (F8/E8 on FCCSP104)
- 300 Ohm 1% resistor on RESEXTUSB3 pad to ground
- PI5USB30213A or equivalent USB-C SS mux (ENB=GND, PORT=GND for device mode)

Critical firmware init:
- PLL_CLKREF_SEL (offset 0x10040, bits [15:14]) must be set to 0b10
  to select external differential REFINCLK for USB3 PHY CDR.
  Default 0b11 (internal) does NOT work for SuperSpeed.

Reference: Lattice USB 2.0/3.2 IP User Guide (FPGA-IPUG-02237-1.5)
"""

from migen import *

from litex.gen import *

from litex.soc.interconnect     import stream, wishbone
from litex.soc.interconnect.csr import *


class USB23Primitive(LiteXModule):
    """Low-level wrapper for the LIFCL-33U USB23 hard macro primitive.

    Directly instantiates the USB23 Verilog primitive with all port connections.
    REFINCLKEXTP/M (F8/E8) are dedicated APIO pins in Bank 80 — they are fixed
    in the package and do not need (or accept) PDC ldc_set_location constraints.

    Parameters
    ----------
    pads : Record
        Platform pads with: dp, dm, sstxp, sstxm, ssrxp, ssrxm, vbus, refclkp, refclkm
    clk60 : Signal
        60 MHz clock for USBPHY_REFCLK_ALT and USB_SUSPENDCLK
    clk100 : Signal or None
        100 MHz clock for USB3_MCUCLK and LMMICLK (uses clk60 if None)
    resetn : Signal
        Active-low system reset
    """
    def __init__(self, pads, clk60, resetn, clk100=None):
        if clk100 is None:
            clk100 = clk60

        # LMMI Configuration Interface
        self.lmmi_request     = Signal()
        self.lmmi_wr_rdn      = Signal()
        self.lmmi_offset      = Signal(17)
        self.lmmi_wdata       = Signal(32)
        self.lmmi_rdata       = Signal(32)
        self.lmmi_rdata_valid = Signal()
        self.lmmi_ready       = Signal()

        # AXI4 Master Interface
        self.axim_awaddr  = Signal(32)
        self.axim_awburst = Signal(2)
        self.axim_awcache = Signal(4)
        self.axim_awid    = Signal(8)
        self.axim_awlen   = Signal(8)
        self.axim_awprot  = Signal(3)
        self.axim_awsize  = Signal(3)
        self.axim_awlock  = Signal(2)
        self.axim_awready = Signal()
        self.axim_awvalid = Signal()

        self.axim_wdata  = Signal(64)
        self.axim_wstrb  = Signal(8)
        self.axim_wlast  = Signal()
        self.axim_wready = Signal()
        self.axim_wvalid = Signal()

        self.axim_araddr  = Signal(32)
        self.axim_arburst = Signal(2)
        self.axim_arcache = Signal(4)
        self.axim_arid    = Signal(8)
        self.axim_arlen   = Signal(8)
        self.axim_arprot  = Signal(3)
        self.axim_arsize  = Signal(3)
        self.axim_arlock  = Signal(2)
        self.axim_arready = Signal()
        self.axim_arvalid = Signal()

        self.axim_rdata  = Signal(64)
        self.axim_rid    = Signal(8)
        self.axim_rresp  = Signal(2)
        self.axim_rlast  = Signal()
        self.axim_rready = Signal()
        self.axim_rvalid = Signal()

        self.axim_bid    = Signal(8)
        self.axim_bresp  = Signal(2)
        self.axim_bready = Signal()
        self.axim_bvalid = Signal()

        # Interrupt
        self.interrupt = Signal()

        # # #

        # Optional RESEXT pad
        resext = pads.resext if hasattr(pads, "resext") else Signal()

        self.specials += Instance("USB23",
            p_USB_MODE = "USB23",
            p_GSR      = "ENABLED",

            # Clocks
            i_USBPHY_REFCLK_ALT = clk60,
            i_USB3_MCUCLK       = clk100,
            i_USB_SUSPENDCLK    = clk60,
            i_LMMICLK           = clk100,
            i_XOIN18            = 0,
            i_REFINCLKEXTP      = pads.refclkp,
            i_REFINCLKEXTM      = pads.refclkm,

            # Resets
            i_USB3_SYSRSTN = resetn,
            i_USB_RESETN   = resetn,
            i_USB2_RESET   = ~resetn,

            # USB 2.0
            io_DP = pads.dp,
            io_DM = pads.dm,

            # USB 3.0 SuperSpeed
            i_RXM = pads.ssrxm,
            i_RXP = pads.ssrxp,
            o_TXM = pads.sstxm,
            o_TXP = pads.sstxp,

            # LMMI
            i_LMMIRESETN     = resetn,
            i_LMMIREQUEST    = self.lmmi_request,
            i_LMMIWRRD_N     = self.lmmi_wr_rdn,
            i_LMMIOFFSET     = self.lmmi_offset,
            i_LMMIWDATA      = self.lmmi_wdata,
            o_LMMIRDATAVALID = self.lmmi_rdata_valid,
            o_LMMIREADY      = self.lmmi_ready,
            o_LMMIRDATA      = self.lmmi_rdata,

            # AXI4 Master
            o_XMAWADDR  = self.axim_awaddr,
            o_XMAWBURST = self.axim_awburst,
            o_XMAWCACHE = self.axim_awcache,
            o_XMAWID    = self.axim_awid,
            o_XMAWLEN   = self.axim_awlen,
            o_XMAWPROT  = self.axim_awprot,
            o_XMAWSIZE  = self.axim_awsize,
            o_XMAWLOCK  = self.axim_awlock,
            i_XMAWREADY = self.axim_awready,
            o_XMAWVALID = self.axim_awvalid,
            o_XMWDATA   = self.axim_wdata,
            o_XMWSTRB   = self.axim_wstrb,
            o_XMWLAST   = self.axim_wlast,
            i_XMWREADY  = self.axim_wready,
            o_XMWVALID  = self.axim_wvalid,
            o_XMARADDR  = self.axim_araddr,
            o_XMARBURST = self.axim_arburst,
            o_XMARCACHE = self.axim_arcache,
            o_XMARID    = self.axim_arid,
            o_XMARLEN   = self.axim_arlen,
            o_XMARPROT  = self.axim_arprot,
            o_XMARSIZE  = self.axim_arsize,
            o_XMARLOCK  = self.axim_arlock,
            i_XMARREADY = self.axim_arready,
            o_XMARVALID = self.axim_arvalid,
            i_XMRDATA   = self.axim_rdata,
            i_XMRID     = self.axim_rid,
            i_XMRRESP   = self.axim_rresp,
            i_XMRLAST   = self.axim_rlast,
            o_XMRREADY  = self.axim_rready,
            i_XMRVALID  = self.axim_rvalid,
            i_XMBID     = self.axim_bid,
            i_XMBRESP   = self.axim_bresp,
            o_XMBREADY  = self.axim_bready,
            i_XMBVALID  = self.axim_bvalid,

            # Power/Pad
            io_VBUS        = pads.vbus,
            i_ID           = 1,
            io_RESEXTUSB2  = resext,

            # Interrupt
            o_INTERRUPT = self.interrupt,

            # Unused control signals
            i_STARTRXDETU3RXDET  = 0,
            i_DISRXDETU3RXDET    = 0,
            i_SS_RX_ACJT_EN     = 0,
            i_SS_RX_ACJT_ININ   = 0,
            i_SS_RX_ACJT_INIP   = 0,
            i_SS_RX_ACJT_INIT_EN = 0,
            i_SS_RX_ACJT_MODE   = 0,
            i_SS_TX_ACJT_DRVEN  = 0,
            i_SS_TX_ACJT_DATAIN = 0,
            i_SS_TX_ACJT_HIGHZ  = 0,
            i_SCANEN_CTRL       = 0,
            i_SCANEN_USB3PHY    = 0,
            i_SCANEN_CGUSB3PHY  = 0,
            i_SCANEN_USB2PHY    = 0,
        )


class USB23(LiteXModule):
    """Lattice LIFCL-33U USB 3.2 Gen1 / USB 2.0 PHY with Wishbone LMMI bridge.

    Provides a Wishbone interface to the USB23 LMMI configuration port for
    firmware control of the USB controller, plus the AXI4 DMA master interface.

    The internal RISC-V MCU handles USB protocol — the Wishbone LMMI bridge
    is for register-level access from the LiteX SoC (optional).

    Parameters
    ----------
    platform : LatticeNexusPlatform
        LiteX platform instance
    pads : Record
        USB pads from platform.request("usb")
    clk60 : Signal
        60 MHz clock
    clk100 : Signal or None
        100 MHz clock (falls back to clk60 if None)
    """
    def __init__(self, platform, pads, clk60, resetn, clk100=None):
        self.bus       = wishbone.Interface(data_width=32, address_width=17, addressing="byte")
        self.interrupt = Signal()

        # # #

        # USB23 Primitive
        self.usb23 = USB23Primitive(
            pads   = pads,
            clk60  = clk60,
            clk100 = clk100,
            resetn = resetn,
        )

        # Interrupt
        self.comb += self.interrupt.eq(self.usb23.interrupt)

        # Wishbone-to-LMMI bridge
        self.comb += [
            self.usb23.lmmi_request.eq(self.bus.cyc & self.bus.stb),
            self.usb23.lmmi_wr_rdn.eq(self.bus.we),
            self.usb23.lmmi_offset.eq(self.bus.adr),
            self.usb23.lmmi_wdata.eq(self.bus.dat_w),
            self.bus.dat_r.eq(self.usb23.lmmi_rdata),
            self.bus.ack.eq(
                self.usb23.lmmi_rdata_valid |
                (self.usb23.lmmi_ready & self.bus.we)
            ),
        ]

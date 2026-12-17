package com.fogmode.journey;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

import org.springframework.format.annotation.DateTimeFormat;

import jakarta.validation.Valid;
import jakarta.validation.constraints.FutureOrPresent;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

public class JourneyRequest {

    @NotNull(message = "Travel date is required")
    @FutureOrPresent(message = "Travel date cannot be in the past")
    @DateTimeFormat(iso = DateTimeFormat.ISO.DATE)
    private LocalDate travelDate;

    @Valid
    @Size(min = 1, max = 4, message = "Add between 1 and 4 train legs")
    private List<JourneyLeg> legs = new ArrayList<>();

    @Size(max = 500, message = "Free text is limited to 500 characters")
    private String freeText;

    public LocalDate getTravelDate() {
        return travelDate;
    }

    public void setTravelDate(LocalDate travelDate) {
        this.travelDate = travelDate;
    }

    public List<JourneyLeg> getLegs() {
        return legs;
    }

    public void setLegs(List<JourneyLeg> legs) {
        this.legs = legs;
    }

    public String getFreeText() {
        return freeText;
    }

    public void setFreeText(String freeText) {
        this.freeText = freeText;
    }
}